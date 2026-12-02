"""Diagnosis knowledge indexed by ICD-11 code, for the diagnosis check (docs/prompt_findings.md, Diagnosis).

The knowledge base (data/rag/guideline_facts_merged.jsonl) names conditions and symptoms in free text ("PAD",
"Common causes of dyspnea"), so keyword lookup misses most of them. Built once, offline:
  1. the diagnosis-related facts (criteria, possible diseases for a symptom, clues, rule-outs, red flags, tests) of
     the textbooks and Bangladesh guidelines are collected;
  2. each condition or symptom name gets candidate ICD-11 codes (word overlap with the official titles + the app's
     ICD search), and the local base model picks the code that means the same condition (or the closest broader
     one), or none;
  3. data/rag/dx_facts_icd.jsonl holds each fact with its codes; data/rag/dx_name_icd.json caches name -> code, so a
     rebuild only asks about names it has not seen (new knowledge).
At check time `facts_for(code)` returns the facts of a diagnosis code (then its broader codes), Bangladesh sources
first. No patient data is used here.

Build:  python -m audit_pipeline.dx_knowledge build      (needs the vLLM server on port 8000)
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import sys
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from typing import Any

_RAG = Path(__file__).resolve().parent / "data" / "rag"
SOURCE_FACTS = _RAG / "guideline_facts_merged.jsonl"
FACTS_FILE = _RAG / "dx_facts_icd.jsonl"
NAMES_FILE = _RAG / "dx_name_icd.json"
# The symptom each Symptom-to-Diagnosis fact starts from (fact id -> symptom): the merged knowledge file dropped it.
S2D_SYMPTOMS = _RAG / "dx_s2d_symptoms.json"

# Fact types that say something about recognising a condition (not treating it).
DX_FACT_TYPES = {
    "diagnostic_criteria", "differential_diagnosis", "diagnostic_clue", "rule_out", "red_flag", "leading_hypothesis",
    "active_alternative", "recommended_investigation", "classification", "symptom_criteria", "diagnostic_test",
    "diagnostic_algorithm", "warning_sign", "danger_sign", "clinical_diagnosis", "evidence_based_diagnosis",
    "emergency_criteria", "screening_criteria",
}
# Bangladesh guidelines are the clinic standard; then the textbooks.
def source_rank(source_id: str) -> int:
    if source_id.startswith(("bd_", "national")):
        return 0
    if source_id.startswith("who_"):
        return 1
    return 2 if source_id == "davidson_25e" else 3


_NON_DIAGNOSIS_CHAPTERS = ("X", "V", "23", "26")
_STOP = {"of", "the", "and", "or", "in", "to", "with", "without", "due", "a", "an", "for", "by", "on", "other",
         "unspecified", "specified", "disease", "diseases", "disorder", "disorders", "syndrome", "acute", "chronic"}


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word


def _words(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", text.casefold()) if w not in _STOP and len(w) > 1]


def _norm(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", name.casefold()).split())


class _Titles:
    """Word-overlap search over the ICD-11 titles (idf-weighted), for candidate codes."""

    def __init__(self, database: Path) -> None:
        with closing(sqlite3.connect(database)) as con:
            self.rows = [r for r in con.execute("SELECT code, title, chapter_no FROM diagnoses")
                         if r[2] not in _NON_DIAGNOSIS_CHAPTERS]
        self.index: dict[str, list[int]] = defaultdict(list)
        for i, (_code, title, _ch) in enumerate(self.rows):
            for w in set(_words(title)):
                self.index[w].append(i)
        n = len(self.rows)
        self.idf = {w: math.log(n / len(ids)) for w, ids in self.index.items()}

    def search(self, text: str, limit: int) -> list[tuple[str, str]]:
        score: Counter[int] = Counter()
        hits: Counter[int] = Counter()
        words = set(_words(text))
        for w in words:
            for i in self.index.get(w, ()):
                score[i] += self.idf[w]
                hits[i] += 1
        # titles that match more of the words first, then rarer words, then shorter titles (the general entry
        # before its subtypes)
        # a general stem code (1B10) before the subcodes (1B12.1 Tuberculosis of eye)
        best = sorted(score, key=lambda i: (-hits[i], -score[i], "." in self.rows[i][0], len(self.rows[i][1])))[:limit]
        return [(self.rows[i][0], self.rows[i][1]) for i in best]


def dx_facts(source: Path = SOURCE_FACTS) -> list[dict[str, Any]]:
    symptoms = json.loads(S2D_SYMPTOMS.read_text(encoding="utf-8")) if S2D_SYMPTOMS.is_file() else {}
    out = []
    with source.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("source_id") == "medicine_kb_annotated" or r.get("fact_type") not in DX_FACT_TYPES:
                continue
            out.append({**r, "symptom": r.get("symptom") or symptoms.get(str(r.get("fact_id")), "")})
    return out


def _names(fact: dict[str, Any]) -> tuple[str, str]:
    """(condition, symptom) names to code. A condition written as a list of possible diseases ("heart failure, copd,
    asthma") is not one condition: the fact is found through its symptom and the model reads the list."""
    condition = str(fact.get("condition") or "")
    if condition.count(",") >= 2:
        condition = ""
    return _norm(condition), _norm(str(fact.get("symptom") or ""))


# ---------------------------------------------------------------- mapping names to codes with the local model

_VLLM = "http://localhost:8000/v1/chat/completions"
# Step A, without candidates (shown candidates were copied back as the "standard name"): what the name is and how
# ICD-11 words it.
WORDING = """Names from medical textbooks. For each name write:
"kind": "condition" if it names a disease, symptom, sign, finding or abnormal result, or is about one (its causes,
differential, complications, criteria); "not_condition" if it names a test, procedure, treatment, a group of people,
anatomy or a general topic.
"icd_wording": for a condition, the condition it is about, written as ICD-11 would title it, in ICD-11's own official
wording with abbreviations expanded; "" otherwise.
"other_names": for a condition, up to 3 other names it is known by in medical classifications (the formal disease
name, the cause-based name, the organ-based name); [] otherwise.
Answer with JSON only: {{"answers": [{{"n": 1, "kind": "condition|not_condition", "icd_wording": "", "other_names": []}}, ...]}}

{items}"""
# Step B: the code, with the candidates found by the name and by its ICD wording.
PICK = """Map each condition from a medical textbook to an ICD-11 MMS code from its candidates. First "match":
"same" if a candidate means the same condition; else "broader" if a candidate is a wider category the condition is
a kind of; else "none". Then "code": that candidate's code, or "none". Exactly one answer per numbered condition,
not one per candidate.
Answer with JSON only: {{"answers": [{{"n": 1, "match": "same|broader|none", "code": ""}}, ...]}}

{items}"""


# Step C, only for "broader" picks: the model often called a narrower subtype "broader" ("arthritis" -> psoriatic
# arthritis). Asked on its own, which of the two is wider.
WIDER = """For each pair, compare the condition named in A with the ICD-11 category B.
"wider": "B" if B includes A as one of its kinds (or means the same), "A" if B is only one kind of A (a subtype),
"neither" if B is a different condition.
Answer with JSON only: {{"answers": [{{"n": 1, "wider": "A|B|neither"}}, ...]}}

{items}"""


def _ask(prompt: str, model: str, max_tokens: int) -> str:
    body = json.dumps({
        "model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0,
        "max_tokens": max_tokens, "chat_template_kwargs": {"enable_thinking": False},
    }).encode()
    req = urllib.request.Request(_VLLM, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.load(resp)["choices"][0]["message"]["content"]


def _json(text: str) -> Any:
    start = text.find("{")
    try:
        return json.JSONDecoder().raw_decode(text[start:])[0] if start >= 0 else None
    except ValueError:
        return None


def _answers(prompt: str, batch: list[str], model: str, per_item: int) -> dict[str, dict[str, Any]]:
    data = _json(_ask(prompt, model, per_item * len(batch) + 60)) or {}
    out = {}
    rank = {"same": 0, "broader": 1}
    for a in data.get("answers") or [] if isinstance(data, dict) else []:
        try:
            name = batch[int(a.get("n")) - 1]
        except (TypeError, ValueError, IndexError, AttributeError):
            continue
        # one name answered more than once: keep the first best match ("same" before "broader" before "none")
        if name not in out or rank.get(str(a.get("match")), 2) < rank.get(str(out[name].get("match")), 2):
            out[name] = a
    return out


def _candidates(queries: list[str], titles: _Titles, icd: Any) -> list[tuple[str, str]]:
    """Candidates from each query (the ICD wording first), taken in turn so one query cannot crowd out another."""
    lists = []
    for q in dict.fromkeys(x for x in queries if x):
        lists += [[(r["code"], r["title"]) for r in icd.search(q, 5)], titles.search(q, 6)]
    found = [item for group in zip(*[lst + [None] * (6 - len(lst)) for lst in lists]) for item in group if item]
    return list(dict.fromkeys(found))[:24]


def _run(batches: list[list[str]], job, workers: int, label: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(workers) as pool:
        for i, result in enumerate(pool.map(job, batches), 1):
            out.update(result)
            if i % 25 == 0:
                print(f"  {label}: {i}/{len(batches)} batches", flush=True)
    return out


def map_names(names: Iterable[str], cache: dict[str, Any], workers: int = 4) -> dict[str, Any]:
    """Codes for names not yet in `cache`: step A (kind, ICD wording), then step B (pick among candidates)."""
    from .icd11_terminology import DEFAULT_DATABASE, ICD11Terminology

    icd = ICD11Terminology()
    titles = _Titles(DEFAULT_DATABASE)
    model = json.load(urllib.request.urlopen("http://localhost:8000/v1/models"))["data"][0]["id"]
    todo = sorted({n for n in names if n and n not in cache})
    split = lambda items, size: [items[i:i + size] for i in range(0, len(items), size)]  # noqa: E731

    def wording(batch: list[str]) -> dict[str, dict[str, Any]]:
        items = "\n".join(f"{i}. {n}" for i, n in enumerate(batch, 1))
        return _answers(WORDING.format(items=items), batch, model, 70)

    step_a = _run(split(todo, 20), wording, workers, "wording")
    conditions = [n for n in todo if str(step_a.get(n, {}).get("kind")) == "condition"]
    def queries(n: str) -> list[str]:
        others = step_a[n].get("other_names") or []
        return [str(step_a[n].get("icd_wording") or ""), *[str(o) for o in others if isinstance(o, str)][:3], n]

    cands = {n: _candidates(queries(n), titles, icd) for n in conditions}

    def pick(batch: list[str]) -> dict[str, dict[str, Any]]:
        items = "\n".join(
            f"{i}. {n}\n" + "\n".join(f"   {c} {t}" for c, t in cands[n]) for i, n in enumerate(batch, 1)
        )
        return _answers(PICK.format(items=items), batch, model, 30)

    step_b = _run(split(conditions, 8), pick, workers, "codes")
    titles_by_code = {c: t for cs in cands.values() for c, t in cs}
    broader = [n for n in conditions if str(step_b.get(n, {}).get("match")) == "broader"]

    def wider(batch: list[str]) -> dict[str, dict[str, Any]]:
        items = "\n".join(f"{i}. A: {n}   B: {titles_by_code.get(str(step_b[n].get('code')), '')}"
                          for i, n in enumerate(batch, 1))
        return _answers(WIDER.format(items=items), batch, model, 20)

    step_c = _run(split(broader, 15), wider, workers, "check broader")
    for n in todo:
        a, b = step_a.get(n, {}), step_b.get(n, {})
        code = str(b.get("code") or "none").strip()
        match = str(b.get("match") or "none")
        if code not in {c for c, _ in cands.get(n, [])} or match not in ("same", "broader"):
            code, match = "none", "none"
        elif match == "broader" and str(step_c.get(n, {}).get("wider")) != "B":
            # the code is one kind of the name ("hypertension" -> essential hypertension): kept, and the facts are
            # filed under the code's parent group (build), since a fact about the whole condition holds for each kind
            if str(step_c.get(n, {}).get("wider")) == "A":
                match = "narrower"
            else:
                code, match = "none", "none"
        if a:  # a name with no answer at all is asked again on the next build
            cache[n] = {"kind": a.get("kind"), "icd_wording": a.get("icd_wording") or "", "match": match, "code": code,
                        "checked": True, "search": 3}
    return cache


def build() -> None:
    facts = dx_facts()
    cache = json.loads(NAMES_FILE.read_text(encoding="utf-8")) if NAMES_FILE.is_file() else {}
    # "broader" picks made before step C existed are asked again
    cache = {n: v for n, v in cache.items() if (v.get("match") != "broader" or v.get("checked"))
             and not (v.get("match") == "narrower" and v.get("code") == "none")
             and not (v.get("kind") == "condition" and v.get("code") == "none" and v.get("search") != 3)}
    names = {n for f in facts for n in _names(f)}
    print(f"{len(facts)} diagnosis facts, {len(names)} names, {len(names - set(cache))} new")
    cache = map_names(names, cache)
    NAMES_FILE.write_text(json.dumps(cache, indent=0, ensure_ascii=False), encoding="utf-8")
    coded = 0
    with FACTS_FILE.open("w", encoding="utf-8") as out:
        for i, f in enumerate(facts):
            cond, sym = _names(f)
            codes = {}
            for kind, n in (("condition", cond), ("symptom", sym)):
                entry = cache.get(n, {})
                if entry.get("code", "none") == "none":
                    continue
                if entry.get("match") == "narrower":
                    codes[f"{kind}_group"] = _icd_tree()[0].get(entry["code"], ("", 0))[0]
                else:
                    codes[f"{kind}_code"] = entry["code"]
            codes = {k: v for k, v in codes.items() if v}
            coded += bool(codes)
            out.write(json.dumps({
                "id": f.get("fact_id") or f"dx{i}", **codes, "condition": f.get("condition") or "",
                "symptom": f.get("symptom") or "", "fact_type": f.get("fact_type"), "source_id": f.get("source_id"),
                "rank": source_rank(str(f.get("source_id") or "")), "patient_group": f.get("patient_group") or "",
                "possible_conditions": f.get("possible_conditions") or [], "fact_text": f.get("fact_text") or "",
                "reviewed": f.get("validation_status") not in (None, "", "vision_llm_extracted_not_reviewed"),
            }, ensure_ascii=False) + "\n")
    print(f"wrote {FACTS_FILE.name}: {coded}/{len(facts)} facts have a code")


# ---------------------------------------------------------------- lookup at check time

# Facts that say how to recognise a condition come first; tests and red flags after.
_TYPE_ORDER = {t: i for i, t in enumerate((
    "diagnostic_criteria", "clinical_diagnosis", "classification", "symptom_criteria", "evidence_based_diagnosis",
    "diagnostic_clue", "differential_diagnosis", "leading_hypothesis", "active_alternative", "rule_out",
    "red_flag", "danger_sign", "warning_sign", "emergency_criteria", "diagnostic_algorithm", "diagnostic_test",
    "recommended_investigation", "screening_criteria",
))}


@lru_cache(maxsize=1)
def _by_code() -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    by_cond: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_sym: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if FACTS_FILE.is_file():
        with FACTS_FILE.open(encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                # a fact filed under a parent group is keyed by the group's id (an ICD parent uri)
                for key in ("condition_code", "condition_group"):
                    if r.get(key):
                        by_cond[r[key]].append(r)
                for key in ("symptom_code", "symptom_group"):
                    if r.get(key):
                        by_sym[r[key]].append(r)
    for table in (by_cond, by_sym):
        for rows in table.values():
            rows.sort(key=lambda r: (_TYPE_ORDER.get(r["fact_type"], 99), r["rank"]))
    return by_cond, by_sym


@lru_cache(maxsize=1)
def _icd_tree() -> tuple[dict[str, tuple[str, int]], dict[str, list[str]]]:
    from .icd11_terminology import DEFAULT_DATABASE

    with closing(sqlite3.connect(DEFAULT_DATABASE)) as con:
        rows = con.execute("SELECT code, parent_uri, is_residual FROM diagnoses").fetchall()
    info = {code: (parent or "", residual) for code, parent, residual in rows}
    children: dict[str, list[str]] = defaultdict(list)
    for code, parent, _res in rows:
        children[parent or ""].append(code)
    return info, children


def _broader(code: str) -> list[str]:
    """The code, its broader codes by ICD-11 code shape (CA40.0Z -> CA40.0 -> CA40), then the codes under the same
    parent that mean the same parent condition: the "unspecified"/"other specified" ones, and for such a code all
    its siblings (1D20 Dengue without warning signs <-> 1D2Z Dengue, unspecified: their parent has no code)."""
    out = [code]
    while "." in code:
        code = code[:-1].rstrip(".")
        out.append(code)
    info, children = _icd_tree()
    for c in list(out):
        parent, residual = info.get(c, ("", 0))
        if parent:
            out += [s for s in children[parent] if residual or info[s][1]]
    # facts filed under a subcode are about this condition too (1A40 Gastroenteritis <- 1A40.Z)
    out[1:1] = sorted(c for c in info if c.startswith(out[0] + "."))
    # last, facts about the whole group the code belongs to (filed under its parent: "hypertension" for BA00)
    out += [info[c][0] for c in list(out) if info.get(c, ("", 0))[0]]
    return list(dict.fromkeys(out))


_CHILD = re.compile(r"child|infant|neonat|newborn|pediatric|paediatric|adolescent|young infant|month")
_ADULT = re.compile(r"adult|pregnan|elderly|older|women|\bmen\b")


def suits_age(fact: dict[str, Any], age: float | None) -> bool:
    """A fact written for children is left out for an adult, and one written for adults for a child (under 12)."""
    if age is None:
        return True
    group = str(fact.get("patient_group") or "").casefold()
    if not group or group in {"all", "general"}:
        return True
    return bool(_CHILD.search(group)) if age < 12 else bool(_ADULT.search(group)) or not _CHILD.search(group)


# a fact about pregnancy (by its patient group or its own words) is left out for a man, a child or a woman past 55
_PREGNANCY = re.compile(r"pregnan|mother|intrapartum|antenatal|postpartum|gestation|f(o)?etal|\bctg\b|cardiotocograph")
_MALE_ONLY = re.compile(r"\bmen\b|\bmale\b|prostat")


def suits_sex(fact: dict[str, Any], sex: str, age: float | None) -> bool:
    """sex: "male", "female" or "" (unknown: every fact suits)."""
    group = str(fact.get("patient_group") or "").casefold()
    text = str(fact.get("fact_text") or "").casefold()
    if sex == "male" or (sex == "female" and age is not None and not 12 <= age <= 55):
        if _PREGNANCY.search(group) or _PREGNANCY.search(text):
            return False
    if sex == "female" and _MALE_ONLY.search(group):
        return False
    return True


def facts_for(code: str, *, as_symptom: bool = False, types: set[str] | None = None, limit: int = 3,
              age: float | None = None, name: str = "", case: str = "", sex: str = "") -> list[dict]:
    """Facts about a condition code (or, as_symptom, facts that start from that symptom), most specific code first,
    Bangladesh sources first within a code. With `name` (what the doctor wrote), the facts whose own condition name
    is closest to it come first: under one code the guideline also holds facts about related matters (preventive
    therapy eligibility under tuberculosis). With `case` (the patient's complaints, findings and results), facts that
    speak of what this patient has come first: the warning-sign fact for a dengue patient with abdominal pain."""
    table = _by_code()[1 if as_symptom else 0]
    pool: list[tuple[int, dict[str, Any]]] = []
    for level, c in enumerate(_broader(code.strip().upper())):
        for r in table.get(c, ()):
            if (types is None or r["fact_type"] in types) and suits_age(r, age) and suits_sex(r, sex, age) and all(r is not x for _, x in pool):
                pool.append((level, r))
        if len(pool) >= (200 if name or case else limit):
            break
    if not (name or case):
        return [r for _, r in pool][:limit]
    wanted = set(_words(name))
    seen = set(_words(case)) - wanted - {"day", "week", "month", "year", "time", "today", "normal", "high", "low"}

    def closeness(r: dict[str, Any]) -> float:
        own = set(_words(str(r.get("symptom" if as_symptom else "condition") or "")))
        return len(wanted & own) / len(wanted | own) if own else 0.0

    def about_case(r: dict[str, Any]) -> float:
        text = set(_words(str(r.get("fact_text") or "")))
        return len(seen & text) / (len(seen) or 1)

    pool.sort(key=lambda lr: (-round(closeness(lr[1]) + 2 * about_case(lr[1]), 2), lr[1]["rank"], lr[0],
                              _TYPE_ORDER.get(lr[1]["fact_type"], 99)))
    # near-duplicates (the same fact from two sources) would crowd out other kinds of fact: keep only the first
    picked = []
    pool_out = []
    for _, r in pool:
        own = set(_words(str(r.get("fact_text") or "")))
        if all(len(own & seen_r) / (len(own | seen_r) or 1) < 0.5 for seen_r in picked):
            picked.append(own)
            pool_out.append(r)
        if len(pool_out) >= limit:
            break
    return pool_out


@lru_cache(maxsize=1)
def _name_codes() -> dict[str, str]:
    cache = json.loads(NAMES_FILE.read_text(encoding="utf-8")) if NAMES_FILE.is_file() else {}
    return {n: v["code"] for n, v in cache.items() if v.get("code", "none") != "none"}


def code_for_name(text: str) -> str:
    """The code the index gave this name ("dengue fever" -> 1D2Z), trying it also without a leading or trailing
    word ("acute", "fever"); "" when the index does not know it."""
    words = _norm(text).split()
    names = _name_codes()
    for cut in (words, words[1:], words[:-1]):
        name = " ".join(cut)
        if name in names:
            return names[name]
    return ""


if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        build()
    else:
        print(__doc__)
