"""Plan T03.2 check: the app must never block the doctor when the model is slow or down.

Starts a fake model server (OpenAI-style /v1/models and /v1/completions) and a separate audit server on port 8766
that uses it (AUDIT_PROVIDER=vllm), so the real vLLM and the pilot are not touched. Then, for each state of the fake
model server, it sends a section check, a clinical review and a final check, and records the HTTP answer and how
long it took:

- up:    the model answers at once (empty answers: only the plumbing is tested, not the medicine)
- slow:  the model never answers in time (hangs)
- down:  the model server is stopped (connection refused)

What must hold: with the model slow or down, every check returns 503 {"unavailable": true} (never a 200 with an
empty "no concern" result), a down model fails within a few seconds, and saving a section (the app's own server,
not the model) is not involved at all.

    python -m benchmark.never_block_check
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FAKE_PORT, AUDIT_PORT = 8799, 8766
STATE = {"mode": "up"}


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
            time.sleep(600)
        n = len(body.get("prompt") or [1])
        self._send(200, {"choices": [{"index": i, "text": ""} for i in range(n)]})


def post(path: str, payload: dict, timeout: float = 200) -> tuple[int, dict, float]:
    req = urllib.request.Request(f"http://127.0.0.1:{AUDIT_PORT}{path}", json.dumps(payload).encode(),
                                 {"Content-Type": "application/json"})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read()), time.perf_counter() - t
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), time.perf_counter() - t
    except Exception as e:  # noqa: BLE001
        return 0, {"client_error": f"{type(e).__name__}"}, time.perf_counter() - t


def main() -> None:
    env = dict(os.environ)
    for line in Path(".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.split("  #")[0].strip())
    env.update({"AUDIT_PROVIDER": "vllm", "VLLM_BASE_URL": f"http://127.0.0.1:{FAKE_PORT}/v1", "VLLM_TIMEOUT": "20",
                "PYTHONIOENCODING": "utf-8", "PRESCRIPTION_DATA_DIR": str(Path("prescribex-app/backend/data").resolve())})
    os.environ["HF_MODEL"] = env["HF_MODEL"]
    fake = ThreadingHTTPServer(("127.0.0.1", FAKE_PORT), Fake)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    server = subprocess.Popen([sys.executable, "-m", "audit_pipeline.app_server", "serve", "--port", str(AUDIT_PORT)],
                              env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(180):
            try:
                if json.loads(urllib.request.urlopen(f"http://127.0.0.1:{AUDIT_PORT}/health", timeout=3).read()).get("ok"):
                    break
            except Exception:  # noqa: BLE001
                time.sleep(1)
        patient = {"id": 1, "serial": "NB1", "name": "Never Block", "gender": "Male", "dob": "1980-01-01",
                   "ageValue": 46, "ageUnit": "years"}
        visit = {"id": 1, "chiefComplaints": [{"id": 1, "text": "Fever"}]}
        sec = {"patient": patient, "visit": visit, "section": "chiefComplaints", "revision": 1}
        rows = []
        for mode in ("up", "slow", "down"):
            if mode == "down":
                fake.shutdown()
                fake.server_close()
            STATE["mode"] = mode
            for name, path, payload in (("section check", "/audit/section", sec),
                                        # complaints have no second layer since 1 Dec: review the medicine section
                                        ("clinical review", "/audit/review", {
                                            "patient": patient, "section": "rx", "revision": 1, "layer1": [],
                                            "visit": {**visit, "rxList": [{"id": 1, "brand": "Napa",
                                                      "generic": "Paracetamol", "strength": "500 mg", "dose": "1+0+1",
                                                      "duration": "5 days", "instruction": "after meal"}]}}),
                                        ("final check", "/audit", {"patient": patient, "visit": visit, "history": [], "live_audits": {}})):
                code, body, secs = post(path, payload)
                live = body.get("live_audit") or {}
                status = live.get("status") or (body.get("review") or {}).get("status") or (body.get("report") or {}).get("status")
                warns = (live.get("warnings") or (body.get("report") or {}).get("metadata", {}).get("warnings") or [])[:2]
                rows.append({"model": mode, "check": name, "http": code, "unavailable": bool(body.get("unavailable")),
                             "success": body.get("success"), "status": status, "seconds": round(secs, 1),
                             "summary": (live.get("summary") or "")[:90], "warnings": [str(w)[:120] for w in warns]})
                print(f"{mode:5s} {name:16s} HTTP {code}  unavailable={bool(body.get('unavailable'))!s:5s} "
                      f"success={body.get('success')!s:5s} status={rows[-1]['status']!s:14s} {secs:6.1f}s | {rows[-1]['summary']} {rows[-1]['warnings']}", flush=True)
        ok = all(r["http"] == 200 for r in rows if r["model"] == "up") and all(
            r["http"] == 503 and r["unavailable"] for r in rows if r["model"] != "up")
        print("RESULT:", "PASS" if ok else "FAIL")
        Path("benchmark/results/never_block_check.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
