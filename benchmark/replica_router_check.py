"""Several GPUs: does the vLLM provider spread calls over replicas and survive one replica dying? (no GPU needed)

Two stand-in vLLM servers (benchmark.vllm_provider_selftest's fake answers) + one address where nothing listens.
  1. both alive: 40 parallel layer-1 calls are shared between the two replicas (least-loaded)
  2. one replica listed but dead from the start: every call still succeeds (skipped, retried on the live one)
  3. a replica stops in the middle of a run: no call fails
  4. all replicas dead: the provider raises ModelUnavailable at once (the app shows "not available")

    python -m benchmark.replica_router_check
"""

from __future__ import annotations

import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ["VLLM_TIMEOUT"] = "5"
os.environ["VLLM_DOWN_SECONDS"] = "30"

from benchmark import vllm_provider_selftest as fake  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start():
    srv = fake._server()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v1"


def _provider(urls: list[str]):
    os.environ["VLLM_BASE_URL"] = ",".join(urls)
    os.environ["HF_MODEL"] = fake.BASE
    from audit_pipeline.vllm_provider import VLLMProvider

    return VLLMProvider()


def _calls(p, n: int) -> tuple[int, int]:
    def one(_):
        try:
            p._complete(p.lora, [[2, 3, 4]], 5, None)
            return True
        except Exception:  # noqa: BLE001
            return False
    with ThreadPoolExecutor(16) as ex:
        ok = sum(ex.map(one, range(n)))
    return ok, n - ok


def main() -> None:
    results = []
    a, url_a = _start()
    b, url_b = _start()
    dead = f"http://127.0.0.1:{_free_port()}/v1"


    # 1. share
    p = _provider([url_a, url_b])
    counts = {url_a: 0, url_b: 0}
    real_urlopen = __import__("urllib.request").request.urlopen

    def counting(req, *args, **kw):
        for u in counts:
            if req.full_url.startswith(u):
                counts[u] += 1
                time.sleep(0.05)       # a little service time so calls overlap
        return real_urlopen(req, *args, **kw)

    import urllib.request as ur
    ur.urlopen = counting
    ok, bad = _calls(p, 40)
    share = min(counts.values()) / max(1, sum(counts.values()))
    results.append(("1 two live replicas share the load", bad == 0 and share >= 0.3,
                    f"ok {ok}, failed {bad}, split {counts[url_a]}/{counts[url_b]}"))
    ur.urlopen = real_urlopen

    # 2. one dead from the start
    p = _provider([dead, url_a])
    t0 = time.perf_counter()
    ok, bad = _calls(p, 30)
    results.append(("2 dead replica skipped", bad == 0, f"ok {ok}, failed {bad}, {time.perf_counter() - t0:.1f}s"))

    # 3. replica stops mid-run
    p = _provider([url_a, url_b])
    stopper = threading.Timer(0.3, lambda: (b.shutdown(), b.server_close()))
    stopper.start()
    ok1, bad1 = _calls(p, 30)
    time.sleep(0.4)
    ok2, bad2 = _calls(p, 30)
    results.append(("3 replica dies mid-run, no failed call", bad1 + bad2 == 0, f"ok {ok1 + ok2}, failed {bad1 + bad2}"))

    # 4. all dead
    a.shutdown()
    a.server_close()
    from audit_pipeline.vllm_provider import ModelUnavailable

    t0 = time.perf_counter()
    try:
        p._complete(p.lora, [[2, 3]], 5, None)
        fine = False
    except ModelUnavailable:
        fine = True
    results.append(("4 all replicas dead -> ModelUnavailable fast", fine and time.perf_counter() - t0 < 6,
                    f"{time.perf_counter() - t0:.2f}s"))

    for name, passed, detail in results:
        print(f"{'ok  ' if passed else 'FAIL'} {name}: {detail}")
    print("PASS" if all(r[1] for r in results) else "FAILED")


if __name__ == "__main__":
    main()
