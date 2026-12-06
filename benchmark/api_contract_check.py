"""Plan T03.1 + T03.2 check: the audit server's answers match the API contract (docs/api/openapi_v1.yaml), and no
check request waits more than 4 seconds.

Like benchmark/never_block_check.py it starts a fake model server (port 8799) and a separate audit server on port 8766
that uses it, so the real vLLM and the pilot are not touched. The fake model answers with empty text: this tests the
plumbing and the answer shapes, not the medicine. States of the fake model server:

- up:    answers at once                    -> 200 within 4 s
- slow:  every model call takes 2 s         -> 202 pending within 4 s, then the answer (200) from /audit/result/<job>
- hang:  never answers                      -> 202 pending, then 503 unavailable when VLLM_TIMEOUT (12 s here) ends
                                              (checks right after that answer 503 at once: the server is marked down)
- down:  stopped                            -> 503 unavailable within 4 s

Also checked: the alert shape on sample findings from both layers (the fake model raises none), /health, a request
without ?wait= (scripts and benchmarks still get the finished answer), and an unknown job id (404).

    python -m benchmark.api_contract_check
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

FAKE_PORT, AUDIT_PORT = 8799, 8766
WAIT, SLOW_SECONDS, MODEL_TIMEOUT = 4, 2, 12
STATE = {"mode": "up"}
SPEC = yaml.safe_load(Path("docs/api/openapi_v1.yaml").read_text(encoding="utf-8"))
SCHEMAS = SPEC["components"]["schemas"]


# --- a small validator for the parts of JSON Schema the spec uses ---------------------------------------------------
_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def _is(value, kind: str) -> bool:
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[kind])


def validate(value, schema: dict, where: str = "$") -> list[str]:
    if "$ref" in schema:
        return validate(value, SCHEMAS[schema["$ref"].rsplit("/", 1)[-1]], where)
    errors: list[str] = []
    for part in schema.get("allOf", []):
        errors += validate(value, part, where)
    kinds = schema.get("type")
    if kinds and not any(_is(value, k) for k in ([kinds] if isinstance(kinds, str) else kinds)):
        return errors + [f"{where}: expected {kinds}, got {type(value).__name__}"]
    if "const" in schema and value != schema["const"]:
        errors.append(f"{where}: expected {schema['const']!r}, got {value!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{where}: {value!r} not in {schema['enum']}")
    if "pattern" in schema and isinstance(value, str) and not re.search(schema["pattern"], value):
        errors.append(f"{where}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, dict):
        errors += [f"{where}: missing {key}" for key in schema.get("required", []) if key not in value]
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                errors += validate(value[key], sub, f"{where}.{key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors += validate(item, schema["items"], f"{where}[{i}]")
    return errors


# --- fake model server -----------------------------------------------------------------------------------------------
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def _send(self, code: int, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        self._send(200, {"data": [{"id": os.environ["HF_MODEL"]}, {"id": "prescribex"}]})

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if STATE["mode"] == "slow":
            time.sleep(SLOW_SECONDS)
        elif STATE["mode"] == "hang":
            time.sleep(600)
        n = len(body.get("prompt") or [1])
        self._send(200, {"choices": [{"index": i, "text": ""} for i in range(n)]})


def call(method: str, path: str, payload: dict | None = None, timeout: float = 60) -> tuple[int, dict, float]:
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{AUDIT_PORT}{path}", data, {"Content-Type": "application/json"},
                                 method=method)
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read()), time.perf_counter() - t
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), time.perf_counter() - t
    except Exception as e:  # noqa: BLE001
        return 0, {"client_error": type(e).__name__}, time.perf_counter() - t


def answer_schema(path: str, code: int) -> dict:
    if code == 202:
        return {"$ref": "#/Pending"}
    if code == 503:
        return {"$ref": "#/Unavailable"}
    if code in (400, 404, 500):
        return {"$ref": "#/Error"}
    return {"$ref": "#/" + {"/audit/section": "SectionAnswer", "/audit/review": "ReviewAnswer"}.get(path, "FinalAnswer")}


def sample_alert_check() -> list[str]:
    """The alert shape for findings of both layers (the fake model raises none)."""
    from audit_pipeline.api_contract import add_alerts

    finding = {"section": "Rx", "rule_id": "Rx.freq.missing", "rule_name": "frequency_missing", "why": "No frequency given.",
               "correction": "Add how often to take it.", "evidence": "Tab Amlodipine", "concern_level": "major"}
    section = add_alerts("/audit/section", {"success": True, "live_audit": {"section": "rx", "status": "critical", "summary": "1 concern requires review.", "findings": [finding]}})
    review = add_alerts("/audit/review", {"success": True, "section": "rx", "review": {"status": "done", "problems": [
        {"entry": "Tab Aspirin", "problem": "Aspirin with a stomach ulcer history. Risk of bleeding.",
         "severity": "critical", "type": "contraindication"}]}})
    final = add_alerts("/audit", {"success": True, "report": {"status": "ok", "errors_by_section": {"Rx": [finding]}}})
    errors = validate(section, {"$ref": "#/SectionAnswer"}, "sample section")
    errors += validate(review, {"$ref": "#/ReviewAnswer"}, "sample review")
    errors += validate(final, {"$ref": "#/FinalAnswer"}, "sample final")
    if not (section["alerts"] and review["alerts"] and final["alerts"]):
        errors.append("sample: an alert is missing")
    elif section["alerts"][0]["id"] != final["alerts"][0]["id"]:
        errors.append("sample: the same finding has different ids in the section and final check")
    if section["alerts"] and section["alerts"][0]["message"] != "Frequency missing":
        errors.append(f"sample: title {section['alerts'][0]['message']!r} is not the app's title")
    app = Path("prescribex-app/src/App.jsx").read_text(encoding="utf-8")
    block = app[app.index("const AUDIT_FINDING_LABELS = {"):]
    labels = dict(re.findall(r"^\s*'([^']+)':\s*'([^']*)',?\s*$", block[:block.index("\n};")], re.M))
    titles = json.loads(Path("audit_pipeline/configs/alert_titles.json").read_text(encoding="utf-8"))
    if labels != titles:
        errors.append("audit_pipeline/configs/alert_titles.json differs from AUDIT_FINDING_LABELS in App.jsx")
    print("sample alerts:", json.dumps([section["alerts"][0], review["alerts"][0]], ensure_ascii=False, indent=1))
    return errors


def main() -> None:
    env = dict(os.environ)
    for line in Path(".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.split("  #")[0].strip())
    env.update({"AUDIT_PROVIDER": "vllm", "VLLM_BASE_URL": f"http://127.0.0.1:{FAKE_PORT}/v1",
                "VLLM_TIMEOUT": str(MODEL_TIMEOUT), "PYTHONIOENCODING": "utf-8",
                "PRESCRIPTION_DATA_DIR": str(Path("prescribex-app/backend/data").resolve())})
    os.environ["HF_MODEL"] = env["HF_MODEL"]
    problems = sample_alert_check()
    fake = ThreadingHTTPServer(("127.0.0.1", FAKE_PORT), Fake)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    server = subprocess.Popen([sys.executable, "-m", "audit_pipeline.app_server", "serve", "--port", str(AUDIT_PORT)],
                              env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rows = []
    try:
        for _ in range(180):
            code, body, _s = call("GET", "/health", timeout=3)
            if code == 200 and body.get("ok"):
                break
            time.sleep(1)
        problems += validate(body, {"$ref": "#/Health"}, "/health")
        print("health:", {k: body.get(k) for k in ("ok", "provider", "model_version", "api_version")})
        code, body, _s = call("GET", "/audit/result/" + "0" * 32)
        if code != 404:
            problems.append(f"unknown job answered {code}, expected 404")
        patient = {"id": 1, "serial": "AC1", "name": "Contract Check", "gender": "Male", "dob": "1980-01-01",
                   "ageValue": 46, "ageUnit": "years"}
        visit = {"id": 1, "chiefComplaints": [{"id": 1, "text": "Fever"}]}
        sec = {"patient": patient, "visit": visit, "section": "chiefComplaints", "revision": 1}
        # Complaints and history are checked in one call as a case (no second layer since 1 Dec), so the clinical
        # review is tested on the medicine section, which still goes to the model.
        rx_visit = {**visit, "rxList": [{"id": 1, "brand": "Napa", "generic": "Paracetamol", "strength": "500 mg",
                                         "dose": "1+0+1", "duration": "5 days", "instruction": "after meal"}]}
        rev = {"patient": patient, "visit": rx_visit, "section": "rx", "revision": 1, "layer1": []}
        checks = (("section check", "/audit/section", sec), ("clinical review", "/audit/review", rev),
                  ("final check", "/audit", {"patient": patient, "visit": visit, "history": [], "live_audits": {}}))
        code, body, secs = call("POST", "/audit/section", sec)  # no ?wait=: the finished answer, as before
        problems += [] if code == 200 else [f"request without ?wait= answered {code}"]
        problems += validate(body, answer_schema("/audit/section", code), "no-wait section")
        for mode in ("up", "slow", "hang", "down"):
            if mode == "down":
                fake.shutdown()
                fake.server_close()
            STATE["mode"] = mode
            time.sleep(1 if mode != "down" else 0)
            for name, path, payload in checks:
                code, body, first = call("POST", f"{path}?wait={WAIT}", payload)
                problems += validate(body, answer_schema(path, code), f"{mode} {name} first answer")
                pending = code == 202
                started, total, polls = time.perf_counter() - first, first, 0
                while code == 202 and total < 120:
                    time.sleep(body.get("retry_after_seconds", 2))
                    code, body, _s = call("GET", body["result_url"])
                    polls += 1
                    total = time.perf_counter() - started
                    problems += validate(body, answer_schema(path, code), f"{mode} {name} result")
                rows.append({"model": mode, "check": name, "first_http": 202 if pending else code,
                             "first_seconds": round(first, 1), "final_http": code, "final_seconds": round(total, 1),
                             "polls": polls, "alerts": len(body.get("alerts") or [])})
                print(f"{mode:5s} {name:16s} first: HTTP {rows[-1]['first_http']} in {first:4.1f}s | "
                      f"final: HTTP {code} after {total:5.1f}s ({polls} fetches)", flush=True)
        # first answer (None = 200 or 202, whichever came first) -> final answer. Slow: a check that ends within 4 s
        # answers 200 at once; at least one must have gone through "pending".
        expect = {"up": (200, 200), "slow": (None, 200), "hang": (None, 503), "down": (503, 503)}
        if not any(r["model"] == "slow" and r["first_http"] == 202 for r in rows):
            problems.append("slow: no check went through pending")
        for r in rows:
            first, final = expect[r["model"]]
            if r["first_seconds"] > WAIT + 1:
                problems.append(f"{r['model']} {r['check']}: first answer took {r['first_seconds']} s")
            if final != r["final_http"] or (first and first != r["first_http"]):
                problems.append(f"{r['model']} {r['check']}: got {r['first_http']}->{r['final_http']}, "
                                f"expected {first or '200/202'}->{final}")
    finally:
        server.terminate()
    print("\n".join(f"PROBLEM: {p}" for p in problems) or "no problems")
    print("RESULT:", "FAIL" if problems else "PASS")
    Path("benchmark/results/api_contract_check.json").write_text(
        json.dumps({"rows": rows, "problems": problems}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
