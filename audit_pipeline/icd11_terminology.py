"""Offline ICD-11 MMS terminology search for the PrescribeX diagnosis field.

The source is WHO's Simple Tabulation release.  Only coded ``category`` rows
are offered to the prescriber; chapters and non-coded grouping blocks remain
classification structure rather than selectable diagnoses.
"""

from __future__ import annotations

import csv
import json
import os
import re
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path
from typing import Any

RELEASE_ID = "2026-01"
LANGUAGE = "en"
_PACKAGE = Path(__file__).resolve().parent
DEFAULT_SOURCE = _PACKAGE / "data" / "SimpleTabulation-ICD-11-MMS-en-2026-01.zip"
DEFAULT_DATABASE = _PACKAGE / "data" / "icd11_mms_2026_01.sqlite3"
SOURCE_URL = "https://icdcdn.who.int/static/releasefiles/2026-01/SimpleTabulation-ICD-11-MMS-en.zip"
_TABULATION_FILE = "SimpleTabulation-ICD-11-MMS-en.txt"

# ICD-11 chapters that hold codes which are not diagnoses, kept out of the diagnosis search:
#   X  extension codes (infectious agents such as "Dengue virus", vaccines, anatomy, medicaments)
#   V  functioning assessment            23  external causes (how an injury happened)
#   26 traditional medicine patterns
NON_DIAGNOSIS_CHAPTERS = ("X", "V", "23", "26")
_NON_DIAGNOSIS_TITLE_PREFIXES = (
    "national emergency code",  # chapter 25 placeholders
    "international emergency code",
    "need for immunization",  # chapter 24 visit reasons, not diagnoses
)
# Order of chapters among equally good matches: general diseases first, then symptoms (21: "Fever of other or unknown
# origin"), then pregnancy/childbirth (18) and newborn (19) codes, then health-status factors such as "Pregnant
# state" (24) and special codes (25). Pregnancy codes used to come before symptoms, so "pyrexia" offered only
# "Pyrexia of unknown origin following delivery" (pilot feedback, Nov 2026). A search that names pregnancy still
# finds them: only titles that match every typed word are listed.
_SYMPTOM_CHAPTERS = ("21",)
_SPECIAL_GROUP_CHAPTERS = ("18", "19")
_SECONDARY_CHAPTERS = ("24", "25")
SYNONYMS_FILE = _PACKAGE / "configs" / "icd11_synonyms.json"


def _load_synonyms() -> tuple[dict[str, str], dict[str, list[str]]]:
    """(word replacements, clinical term -> ICD-11 codes shown first) from configs/icd11_synonyms.json."""
    try:
        data = json.loads(SYNONYMS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, {}
    words = {str(k).casefold(): str(v).casefold() for k, v in (data.get("words") or {}).items()}
    terms = {" ".join(str(k).casefold().split()): [str(c) for c in v] for k, v in (data.get("terms") or {}).items()}
    return words, terms


_WORDS, _TERMS = _load_synonyms()
# Abbreviations doctors type in the diagnosis box, searched as the full term.
_ABBREVIATIONS = {
    "uti": "urinary tract infection",
    "htn": "hypertension",
    "dm": "diabetes mellitus",
    "t1dm": "type 1 diabetes mellitus",
    "t2dm": "type 2 diabetes mellitus",
    "tb": "tuberculosis",
    "copd": "chronic obstructive pulmonary disease",
    "gerd": "gastro-oesophageal reflux disease",
    "gord": "gastro-oesophageal reflux disease",
    "ckd": "chronic kidney disease",
    "ihd": "ischaemic heart disease",
    "ida": "iron deficiency anaemia",
}


def _clean(value: Any) -> str:
    return str(value or "").strip().lstrip("\ufeff")


def _clean_title(value: Any) -> str:
    return re.sub(r"^\s*(?:-\s*)+", "", _clean(value)).strip()


def _bool(value: Any) -> int:
    return int(_clean(value).casefold() == "true")


def build_database(source: str | Path = DEFAULT_SOURCE, target: str | Path = DEFAULT_DATABASE) -> int:
    """Build an atomic SQLite search database; return the number of diagnoses."""
    source_path, target_path = Path(source), Path(target)
    if not source_path.is_file():
        raise FileNotFoundError(f"ICD-11 source package is missing: {source_path}. Download it from {SOURCE_URL}")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target_path.name}.", dir=target_path.parent)
    os.close(fd)
    temp_path = Path(temp_name)
    count = 0
    try:
        with closing(sqlite3.connect(temp_path)) as con, con:
            con.executescript(
                """
                PRAGMA journal_mode=OFF;
                PRAGMA synchronous=OFF;
                CREATE TABLE diagnoses (
                    code TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    title_norm TEXT NOT NULL,
                    foundation_uri TEXT NOT NULL,
                    linearization_uri TEXT NOT NULL,
                    parent_uri TEXT,
                    chapter_no TEXT,
                    depth_in_kind INTEGER,
                    is_residual INTEGER NOT NULL DEFAULT 0,
                    is_leaf INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                """
            )
            with zipfile.ZipFile(source_path) as archive, archive.open(_TABULATION_FILE) as raw:
                import io

                reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"), delimiter="\t")
                rows = []
                for row in reader:
                    code = _clean(row.get("Code"))
                    title = _clean_title(row.get("Title"))
                    if _clean(row.get("ClassKind")).casefold() != "category" or not code or not title:
                        continue
                    try:
                        depth = int(_clean(row.get("DepthInKind")) or 0)
                    except ValueError:
                        depth = 0
                    rows.append(
                        (
                            code,
                            title,
                            title.casefold(),
                            _clean(row.get("Foundation URI")),
                            _clean(row.get("Linearization URI")),
                            _clean(row.get("Parent")),
                            _clean(row.get("ChapterNo")),
                            depth,
                            _bool(row.get("IsResidual")),
                            _bool(row.get("isLeaf")),
                        )
                    )
                con.executemany("INSERT OR REPLACE INTO diagnoses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
                count = len(rows)
            con.executemany(
                "INSERT INTO metadata(key, value) VALUES (?, ?)",
                (
                    ("release", RELEASE_ID),
                    ("language", LANGUAGE),
                    ("linearization", "mms"),
                    ("source_url", SOURCE_URL),
                    ("records", str(count)),
                ),
            )
            con.execute("CREATE INDEX idx_diagnoses_title_norm ON diagnoses(title_norm)")
            con.commit()
        temp_path.replace(target_path)
    finally:
        temp_path.unlink(missing_ok=True)
    return count


def _title_search(con: sqlite3.Connection, q: str, code_q: str, limit: int) -> list[sqlite3.Row]:
    """Diagnoses whose title matches every word of `q` (or whose code starts with what was typed), best first."""
    tokens = [token for token in re.findall(r"[a-z0-9]+", q) if token]
    if not tokens:
        return []
    # Every typed word must match the start of a word in the title ("uti" must not match "mutism").
    words = "(' ' || replace(replace(replace(replace(title_norm, '-', ' '), ',', ' '), '(', ' '), '/', ' '))"
    where = " AND ".join(f"{words} LIKE ?" for _ in tokens)
    chapters = ", ".join("?" for _ in NON_DIAGNOSIS_CHAPTERS)
    prefixes = " AND ".join("title_norm NOT LIKE ?" for _ in _NON_DIAGNOSIS_TITLE_PREFIXES)
    symptom = ", ".join("?" for _ in _SYMPTOM_CHAPTERS)
    special = ", ".join("?" for _ in _SPECIAL_GROUP_CHAPTERS)
    secondary = ", ".join("?" for _ in _SECONDARY_CHAPTERS)
    sql = f"""
        SELECT code, title, foundation_uri, linearization_uri, parent_uri,
               chapter_no, is_residual, is_leaf
          FROM diagnoses
         WHERE (({where}) OR upper(code) LIKE ?)
           AND chapter_no NOT IN ({chapters}) AND {prefixes}
         ORDER BY CASE
                    WHEN upper(code) = ? THEN 0
                    WHEN upper(code) LIKE ? THEN 1
                    WHEN title_norm = ? THEN 2
                    WHEN {words} LIKE ? THEN 3
                    ELSE 4
                  END,
                  CASE WHEN chapter_no IN ({symptom}) THEN 1 WHEN chapter_no IN ({special}) THEN 2
                       WHEN chapter_no IN ({secondary}) THEN 3 ELSE 0 END,
                  is_residual ASC, depth_in_kind ASC, length(title) ASC, title ASC
         LIMIT ?
    """
    # Ranking: code match, exact title, the whole query at the start of a word ("Type 2 diabetes mellitus" ranks
    # with "Diabetes mellitus in pregnancy"); then general diseases, symptoms, pregnancy/newborn codes and
    # health-status codes; specific before "unspecified"/"other"; broad categories before sub-types; shorter first.
    params = [f"% {token}%" for token in tokens] + [f"{code_q}%"]
    params += [*NON_DIAGNOSIS_CHAPTERS, *(f"{p}%" for p in _NON_DIAGNOSIS_TITLE_PREFIXES)]
    params += [code_q, f"{code_q}%", q, f"% {q}%", *_SYMPTOM_CHAPTERS, *_SPECIAL_GROUP_CHAPTERS, *_SECONDARY_CHAPTERS]
    return con.execute(sql, [*params, limit]).fetchall()


class ICD11Terminology:
    """Small read-only facade around the locally generated ICD-11 database."""

    def __init__(self, database: str | Path = DEFAULT_DATABASE, source: str | Path = DEFAULT_SOURCE) -> None:
        self.database = Path(database)
        self.source = Path(source)

    def ensure_ready(self) -> None:
        if not self.database.is_file():
            build_database(self.source, self.database)

    def status(self) -> dict[str, Any]:
        self.ensure_ready()
        with closing(sqlite3.connect(self.database)) as con, con:
            metadata = dict(con.execute("SELECT key, value FROM metadata"))
        return {"ready": True, **metadata, "database": str(self.database)}

    def search(self, query: Any, limit: int = 12) -> list[dict[str, Any]]:
        self.ensure_ready()
        q = " ".join(_clean(query).casefold().split())
        if not q:
            return []
        limit = max(1, min(int(limit), 25))
        code_q = q.upper()  # codes are matched on what was typed, before abbreviations are expanded
        typed = q.strip(" .,;")
        preferred = list(_TERMS.get(typed, []))
        if len(typed) >= 3:
            # While the doctor is still typing ("pyre"), terms that start with it count too ("pyrexia" -> MG26).
            for term in sorted((t for t in _TERMS if t.startswith(typed) and t != typed), key=len):
                preferred += [code for code in _TERMS[term] if code not in preferred]
        q = _ABBREVIATIONS.get(q, q)
        # Search the words as typed, and again with clinical spellings replaced by ICD-11's ("pyrexia" -> "fever"):
        # "Pyrexia during labour" is an official title, "Fever of other or unknown origin" is what "pyrexia" means.
        # A half-typed last word is completed first ("pyre" -> "pyrexia" -> "fever").
        words = q.split()
        if words and words[-1] not in _WORDS and len(words[-1]) >= 3:
            completed = next((w for w in sorted(_WORDS, key=len) if w.startswith(words[-1])), None)
            if completed:
                words = [*words[:-1], completed]
        replaced = " ".join(_WORDS.get(word, word) for word in words)
        variants = list(dict.fromkeys([replaced, q]) if replaced != q else [q])
        columns = "code, title, foundation_uri, linearization_uri, parent_uri, chapter_no, is_residual, is_leaf"
        with closing(sqlite3.connect(self.database)) as con, con:
            con.row_factory = sqlite3.Row
            # The clinical term's own codes first ("PUO" -> Fever of other or unknown origin), then title matches.
            rows = [
                row
                for code in preferred
                for row in con.execute(f"SELECT {columns} FROM diagnoses WHERE code = ?", (code,)).fetchall()
            ]
            for variant in variants:
                rows += _title_search(con, variant, code_q, limit)
        seen: set[str] = set()
        rows = [row for row in rows if not (row["code"] in seen or seen.add(row["code"]))][:limit]
        return [
            {
                **dict(row),
                "release": RELEASE_ID,
                "language": LANGUAGE,
                "linearization": "mms",
            }
            for row in rows
        ]


__all__ = [
    "DEFAULT_DATABASE",
    "DEFAULT_SOURCE",
    "ICD11Terminology",
    "LANGUAGE",
    "RELEASE_ID",
    "SOURCE_URL",
    "build_database",
]


if __name__ == "__main__":
    total = build_database()
    print(f"Built {DEFAULT_DATABASE} with {total:,} selectable ICD-11 diagnoses ({RELEASE_ID}, {LANGUAGE}).")
