"""Chief complaints checked as one case, in one model call, against a patient note.

Design (team request, Dec 2026; first version by another session as scenario_audit.py on clean-v1):
- The PATIENT NOTE is written by code from what the doctor entered: age and sex, then screening values with a label
  worked out from age-aware reference ranges ("high temperature (101 F)"), examination findings, results, and the
  sections written so far. It is rebuilt on every check, so it follows the doctor's edits. The model never writes or
  labels numbers.
- The complaints are listed together ("; ") so the model sees one case, not unrelated lines, and every complaint keeps
  an id so each alert points at the line to fix.
- One call on the base model replaces the two layers for this section. Checks, in order, per complaint:
    A1 is the term a clear clinical complaint?  If not, that complaint gets A1 only (it cannot be judged further);
       the other complaints are still checked in the same pass, so the doctor sees every problem at once.
    A3 duration: needed for this complaint? written? possible for this patient?
    A4 severity: needed (only where it decides urgency)? written?
    A5 site or side: needed? written?
  and for the case as a whole:
    A2 a complaint impossible for this patient (sex, age, anatomy), or a clearly abnormal recorded finding that no
       complaint mentions. A2 does not stop A3-A5: a missing duration is missing whatever the vitals say.
    A6+ any other specific problem that would change care.
- The model writes its reasoning first and its decisions as fixed words; code turns the decisions into alerts with the
  rule ids the rest of the system uses (alert records, doctor feedback, tests):
    A1 -> CC.1, A2 -> CC.demo (impossible for the patient) or CC.hs (finding not reflected), A3 -> CC.3 (missing) or
    CC.time (written but not believable, e.g. fever for 5 months), A4 -> CC.2, A5 -> CC.4, A6 -> CC.other.
- Problems of one kind are merged into one alert naming every entry ("Duration is not written for 'Fever',
  'Earpain'."); all non-medical entries share one wording. Case and "other" problems about an entry already flagged
  as non-medical are dropped (they restated that alert).
- "Is the written duration believable?" is its own yes/no question (asked inside the duration check, "fever for 5
  months" was passed as written). The model writes a sentence only for an unbelievable duration and just the id for
  a non-medical entry: less output, faster answers. An unbelievable duration on a complaint that is impossible for
  the patient is dropped (one alert for "pregnancy for two days" in a man).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

# --------------------------------------------------------------------------------------------- patient note

_ALIASES = {
    "temp": "temperature",
    "body temperature": "temperature",
    "pulse": "heart rate",
    "pulse rate": "heart rate",
    "hr": "heart rate",
    "sp02": "spo2",
    "spo₂": "spo2",
    "oxygen saturation": "spo2",
    "o2 saturation": "spo2",
    "bp": "blood pressure",
    "rr": "respiratory rate",
    "respiration rate": "respiratory rate",
    "rbs": "blood sugar",
    "random blood sugar": "blood sugar",
    "fbs": "fasting blood sugar",
    "haemoglobin": "hb",
    "hemoglobin": "hb",
}
_NAMES = {"spo2": "SpO2", "bmi": "BMI", "hb": "Hb"}


def _age_years(row: Mapping[str, Any]) -> float | None:
    text = str(row.get("Age", "") or "").strip().casefold()
    m = re.match(r"(\d+(?:\.\d+)?)\s*(y|yr|year|years)?\b", text)
    if not m:
        return None
    value = float(m[1])
    if re.search(r"month|mo\b", text):
        return value / 12
    if re.search(r"day|week", text):
        return 0.0
    return value


def _band(value: float, low: float, high: float) -> str:
    return "low" if value < low else "high" if value > high else "normal"


def _heart_rate_range(age: float | None) -> tuple[float, float]:
    # Paediatric resting ranges (approximate, as used in clinic triage): infants run faster than adults.
    if age is None or age >= 13:
        return 60, 100
    if age < 1:
        return 100, 160
    if age < 3:
        return 90, 150
    if age < 6:
        return 80, 140
    return 70, 120


def _respiratory_range(age: float | None) -> tuple[float, float]:
    if age is None or age >= 13:
        return 12, 20
    if age < 1:
        return 30, 60
    if age < 6:
        return 24, 40
    return 18, 30


def _label(term: str, value: str, age: float | None, sex: str) -> str | None:
    """'high' / 'low' / 'normal' (or a stronger word) for a known measurement, None when it cannot be judged."""
    name = _ALIASES.get(term.strip().casefold(), term.strip().casefold())
    text = value.strip().casefold().replace("°", " ")
    if name == "blood pressure":
        m = re.search(r"(\d{2,3})\s*/\s*(\d{2,3})", text)
        if not m or age is None or age < 18:
            return None
        sys_, dia = int(m[1]), int(m[2])
        if sys_ >= 180 or dia >= 120:
            return "very high"
        if sys_ >= 140 or dia >= 90:
            return "high"
        return "low" if sys_ < 90 else "normal"
    m = re.search(r"(\d+(?:\.\d+)?)", text)
    if not m:
        return None
    number = float(m[1])
    if name == "temperature":
        fahrenheit = number if number > 45 else number * 9 / 5 + 32
        if fahrenheit >= 100.4:
            return "high"
        if fahrenheit >= 99.5:
            return "slightly raised"
        return "low" if fahrenheit < 95 else "normal"
    if name == "heart rate":
        return _band(number, *_heart_rate_range(age))
    if name == "respiratory rate":
        return _band(number, *_respiratory_range(age))
    if name == "spo2":
        if number > 100:
            return None
        return "very low" if number < 90 else "low" if number < 95 else "normal"
    if name == "bmi":
        if age is None or age < 18:
            return None  # children need BMI-for-age charts
        # WHO cut-offs for Asian populations (Bangladesh): overweight from 23, obese from 27.5.
        if number < 18.5:
            return "low"
        return "normal" if number < 23 else "overweight" if number < 27.5 else "obese"
    if name in {"blood sugar", "fasting blood sugar"}:
        mmol = number if number < 35 else number / 18
        high = 7.0 if name == "fasting blood sugar" else 11.1
        return "high" if mmol >= high else "low" if mmol < 3.9 else "normal"
    if name == "hb" and number < 25:
        low = 11 if (age is not None and age < 12) else 12 if sex == "female" else 13
        return "low" if number < low else "normal"
    return None


def _measurements(text: str, age: float | None, sex: str) -> list[str]:
    """'Temperature: 101 F, Pulse Rate: 70' -> ['high temperature (101 F)', 'normal heart rate (70)']."""
    out = []
    for part in re.split(r",\s*(?=[^,:]+:)", text):
        if ":" not in part:
            if part.strip():
                out.append(part.strip())
            continue
        term, value = (s.strip() for s in part.split(":", 1))
        if not term or not value:
            continue
        name = _ALIASES.get(term.casefold(), term.casefold())
        shown = _NAMES.get(name, name if name in _ALIASES.values() else term)
        label = _label(term, value, age, sex)
        out.append(f"{label} {shown} ({value})" if label else f"{shown} ({value})")
    return out


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def patient_note(row: Mapping[str, Any], *, include_cc: bool = True) -> str:
    """A short case note from the record so far, rebuilt on every check (it follows the doctor's edits)."""
    age = _age_years(row)
    sex = {"M": "male", "F": "female"}.get(str(row.get("Gender", "")), "")
    age_text = str(row.get("Age", "") or "").strip()
    if age is not None and re.fullmatch(r"\d+(\.\d+)?", age_text):
        age_text = f"{age_text}-year-old"
    opening = " ".join(p for p in ("A", age_text, sex or "patient") if p)
    sentences = [opening.replace("A 8", "An 8").replace("A 11", "An 11").replace("A 18", "An 18") + "."]
    if include_cc and str(row.get("Chief_Complaint", "") or "").strip():
        complaints = "; ".join(s.strip() for s in str(row["Chief_Complaint"]).split("\n") if s.strip())
        sentences.append(f"Complaints: {complaints}.")
    screening = _measurements(str(row.get("Health_Screening", "") or ""), age, sex)
    if screening:
        text = _join(screening)
        sentences.append(text[0].upper() + text[1:] + ".")
    for field, lead in (
        ("On_Examination", "On examination"),
        ("Systemic_Examination", "Systemic examination"),
        ("Investigation_Results", "Results"),
        ("ANC_Notes", "Antenatal notes"),
        ("Past_History", "Past history"),
        ("Investigation", "Tests ordered"),
        ("Diagnosis", "Diagnosis"),
        ("Medication", "Medicines"),
        ("Advice", "Advice"),
    ):
        value = str(row.get(field, "") or "").strip().replace("\n", "; ")
        if not value:
            continue
        if field == "Investigation_Results":
            value = _join(_measurements(value, age, sex)) or value
        sentences.append(f"{lead}: {value}.")
    return " ".join(sentences)


# --------------------------------------------------------------------------------------------- the check

SYSTEM = (
    "You are an expert prescription auditor for a general outpatient clinic in Bangladesh, checking another doctor's "
    "prescription while it is being written. You report only real problems a careful senior colleague would point "
    "out, and you never invent patient facts. Answer with JSON only."
)

TASK = """PATIENT NOTE (written from the record; the labels high/low/normal were set from reference ranges):
{note}

CHIEF COMPLAINTS, read together as one case (ids in brackets):
{complaints}

Check the chief complaints. First, for EACH complaint id in order:
A1  Is it a clear, understandable clinical complaint? Patient wording, Bangla and common abbreviations are fine.
    Names, numbers and other non-medical words are "unclear". A real medical complaint that cannot happen in this
    patient (pregnancy in a man, erectile dysfunction in a woman) is "clear" here; A2 reports it. For an unclear
    complaint write only its id and term, and go on to the next complaint.
A3  Duration. "duration": "written" if a duration or onset is given INSIDE THIS COMPLAINT'S OWN ENTRY (one duration
    for several symptoms in the same entry counts; a duration in another [id] entry never does), "missing" if not,
    and "not_needed" only for visits that are not a symptom (follow up, report collection, came for a test, pregnancy
    registration without symptoms).    "believable": is the written duration believable for this complaint? "no" when it is longer than the patient's
    age, a pregnancy longer than 10 months, weight loss over one day, or a short-lived symptom lasting far longer
    than it does: fever, cold, sore throat, vomiting or loose motion for months or years (days or weeks was most
    likely meant). Long-standing complaints (joint, back or abdominal pain, itching, weight loss, cough) are
    believable for months. "n/a" when no duration is written.
A4  Severity. NEEDED for symptoms whose severity decides how urgent care is: chest pain, breathlessness or shortness
    of breath, sudden or severe headache, severe abdominal pain, bleeding. For these the answer is "missing" unless
    the entry says how bad it is (mild, moderate, severe, a 0-10 score, or what the patient cannot do because of it).
    NOT needed ("not_needed") for fever, cough, itching, urinary symptoms, routine aches, back, joint or ordinary
    headache, or any symptom present for weeks.
A5  Site and side, two separate questions:
    "site": WHERE the symptom is. "missing" only for a pain, swelling or rash whose place is not said at all ("pain",
    "swelling"); otherwise "written" (the named body part is the site) or "not_needed" (fever, cough, a whole-body
    symptom).
    "side": WHICH ONE, for a body part that exists on both sides or more than once: ear, eye, nostril, arm, hand,
    leg, foot, knee, hip, shoulder, elbow, wrist, ankle, joint of a limb, breast, kidney, tooth. Naming the body part
    ("knee pain", "ear discharge") is the site, NOT the side: the side is "written" only if left, right, both or
    which tooth is stated, otherwise "missing". Midline areas (head, neck, chest, abdomen, back, throat) and single
    organs: "not_needed".

Then, for the case as a whole:
A2  "impossible_for_patient": a complaint that cannot happen in this patient (sex, age or anatomy, e.g. pregnancy or
    vaginal symptoms in a male). "finding_not_reflected": a clearly abnormal finding in the note (high temperature,
    low or very low SpO2, very high blood pressure, a much faster or slower pulse than normal for the age) that no
    complaint mentions. A complaint the recorded values do not confirm right now (fever with a normal temperature
    today) is NOT a problem, and two unusual values together are not a complaint problem. Leave the list empty when
    nothing fits.
A6  Any other specific problem with the complaints that would change care. Usually none.

Write "problem" (one short sentence) only when "believable" is "no", otherwise leave it "".
Answer with JSON only, in this form:
{{"complaints": [{{"id": "CC1", "term": "clear|unclear", "duration": "written|missing|not_needed", "believable": "yes|no|n/a", "severity": "written|missing|not_needed", "site": "written|missing|not_needed", "side": "written|missing|not_needed", "problem": ""}}, {{"id": "CC2", "term": "unclear"}}, ... one for each of the {count} complaints],
 "case": [{{"ids": ["CC2"], "kind": "impossible_for_patient|finding_not_reflected", "reason": "one short sentence"}}],
 "other": [{{"ids": ["CC1"], "reason": "one short sentence"}}],
 "end": true}}"""

_PREFIX = '{"complaints": ['
_STOP = '"end": true}'
_CHOICES = {
    "believable": {"yes", "no", "n/a"},
    "duration": {"written", "missing", "not_needed"},
    "severity": {"written", "missing", "not_needed"},
    "site": {"written", "missing", "not_needed"},
    "side": {"written", "missing", "not_needed"},
}


def complaint_entries(row: Mapping[str, Any]) -> list[str]:
    """One entry per complaint line the doctor wrote (a line may hold several symptoms sharing a duration)."""
    return [s.strip() for s in re.split(r"[\n;]", str(row.get("Chief_Complaint", "") or "")) if s.strip()]


def build_messages(row: Mapping[str, Any]) -> list[dict[str, str]]:
    entries = complaint_entries(row)
    complaints = "; ".join(f"[CC{i}] {text}" for i, text in enumerate(entries, 1))
    task = TASK.format(note=patient_note(row, include_cc=False), complaints=complaints, count=len(entries))
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}]


def _first_json(text: str) -> Any:
    start = text.find("{")
    if start < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(text[start:])[0]
    except ValueError:
        return None


def _finding(rule: str, entry: str, why: str, level: str = "moderate") -> dict[str, Any]:
    return {
        "section": "CC",
        "rule_id": rule,
        "rule_name": rule,
        "why": why,
        "evidence": entry,
        "concern_level": level,
        "confidence": "needs_review",
        "model_first": True,
    }


_ABNORMAL = re.compile(r"\b(high|low|raised|very|overweight|obese)\b", re.IGNORECASE)


def parse_answer(text: str, entries: list[str], note: str = "") -> list[dict[str, Any]] | None:
    """Alerts from the model's decisions; None when the answer is unusable (the caller then retries or falls back)."""
    data = _first_json(text)
    if not isinstance(data, Mapping) or not isinstance(data.get("complaints"), list):
        return None
    by_id = {f"CC{i}": text for i, text in enumerate(entries, 1)}
    decided: dict[str, Mapping[str, Any]] = {}
    for item in data["complaints"]:
        if isinstance(item, Mapping) and str(item.get("id", "")) in by_id:
            decided[str(item["id"])] = item
    if set(decided) != set(by_id):
        return None  # a complaint was skipped: not a complete check
    # Each problem is (group key, rule, entry, model reason or None). Problems of one kind are merged into ONE alert
    # naming every entry ("Duration is not written for 'Fever', 'Earpain'."), so the doctor reads each kind once.
    problems: list[tuple[str, str, str, str | None]] = []
    unclear: set[str] = set()
    flagged: set[str] = set()
    for cid, entry in by_id.items():
        item = decided[cid]
        term = str(item.get("term", "")).strip().casefold()
        if term not in {"clear", "unclear"}:
            return None
        found: list[tuple[str, str, str | None]] = []
        if term == "unclear":
            unclear.add(cid)
            found.append(("term", "CC.1", None))  # A1 stops the other checks for this complaint only
        else:
            values = {k: str(item.get(k, "")).strip().casefold() for k in _CHOICES}
            if any(v not in _CHOICES[k] for k, v in values.items()):
                return None
            problem = str(item.get("problem") or "").strip()
            if values["duration"] == "missing":
                found.append(("duration", "CC.3", None))
            elif values["believable"] == "no":
                found.append(("time", "CC.time", problem or f"The duration written for '{entry}' is not believable."))
            if values["severity"] == "missing":
                found.append(("severity", "CC.2", None))
            if values["site"] == "missing":
                found.append(("site", "CC.4", None))
            elif values["side"] == "missing":
                found.append(("side", "CC.4", None))
        if found:
            flagged.add(cid)
        problems += [(key, rule, entry, why) for key, rule, why in found]
    for group, default_rule in (("case", None), ("other", "CC.other")):
        for item in data.get(group) or []:
            if not isinstance(item, Mapping):
                continue
            kind = str(item.get("kind", "")).strip().casefold()
            rule = default_rule or {"impossible_for_patient": "CC.demo", "finding_not_reflected": "CC.hs"}.get(kind)
            reason = str(item.get("reason", "")).strip()
            named = [str(i) for i in (item.get("ids") or []) if str(i) in by_id]
            # Case and "other" problems restate an alert already given when they point at a non-medical entry ("the
            # name and age are listed as complaints") or, for "other", at an entry that already has an alert.
            # A complaint impossible for this patient is the more specific alert, so it is kept even when the model
            # also called that entry unclear (the "not a clinical complaint" alert for it is dropped below).
            skip = flagged if rule == "CC.other" else set() if rule == "CC.demo" else unclear
            ids = [cid for cid in named if cid not in skip]
            if not rule or not reason or (named and not ids):
                continue
            # "A finding no complaint mentions" needs an abnormal finding in the note; with none it restated another
            # alert ("Pain for 3 days" got side-missing plus this, Dec 2026).
            if rule == "CC.hs" and not _ABNORMAL.search(note):
                continue
            if rule == "CC.hs" and not ids:
                problems.append((rule, rule, "; ".join(by_id.values()), reason))  # about the case, not one line
                continue
            problems += [(rule, rule, by_id[cid], reason) for cid in ids]
    # A complaint impossible for the patient makes its duration moot ("pregnancy for two days" in a man is one alert).
    impossible = {entry for _key, rule, entry, _why in problems if rule == "CC.demo"}
    problems = [p for p in problems if not (p[1] in {"CC.time", "CC.1"} and p[2] in impossible)]
    return _merge(problems)


_TEMPLATES = {
    "term": "Non-medical terms, not clinical complaints: {entries}.",
    "duration": "Duration is not written for {entries}.",
    "severity": "Severity is not written for {entries}; it decides how urgent care is.",
    "site": "Where the symptom is, is not written for {entries}.",
    "side": "Which side (left, right or both) is not written for {entries}.",
}


def _merge(problems: list[tuple[str, str, str, str | None]]) -> list[dict[str, Any]]:
    """One alert per kind of problem, listing every entry it applies to (in the doctor's order)."""
    groups: dict[str, dict[str, Any]] = {}
    for key, rule, entry, why in problems:
        g = groups.setdefault(key, {"rule": rule, "entries": [], "whys": []})
        if entry not in g["entries"]:
            g["entries"].append(entry)
        if why and why not in g["whys"]:
            g["whys"].append(why)
    out = []
    for key, g in groups.items():
        quoted = ", ".join(f"'{e}'" for e in g["entries"])
        why = _TEMPLATES[key].format(entries=quoted) if key in _TEMPLATES else " ".join(g["whys"])
        level = "high" if g["rule"] == "CC.demo" else "moderate"
        out.append(_finding(g["rule"], " | ".join(g["entries"]), why, level))
    return out


def audit_complaints(provider: Any, row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Runs the check; None when the model gave no usable answer twice (the caller falls back to the old check)."""
    entries = complaint_entries(row)
    if not entries:
        return {"findings": [], "patient_note": patient_note(row)}
    messages = build_messages(row)
    note = patient_note(row, include_cc=False)
    budget = min(1600, 220 + 90 * len(entries))
    for _attempt in range(2):
        text = provider.review(messages, budget, prefix=_PREFIX, stop=_STOP)
        findings = parse_answer(text, entries, note)
        if findings is not None:
            return {"findings": findings, "patient_note": patient_note(row), "raw": text}
    return None


__all__ = ["audit_complaints", "build_messages", "complaint_entries", "parse_answer", "patient_note"]
