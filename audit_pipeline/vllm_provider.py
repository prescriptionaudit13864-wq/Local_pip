"""Both audit layers served by one vLLM server: base model loaded once, the fine-tune as a LoRA.

Select with AUDIT_PROVIDER=vllm. The audit logic is exactly LocalChatProvider's (training-format prompts, per-line
prompts, fast-concern decoding, model-first findings, the clinical reviewer's prefix and stop); only the model
calls go to the server instead of to an in-process model:

* layer 1 (fast check) = requests that name the LoRA (VLLM_LORA_NAME);
* layer 2 (clinical reviewer) = requests that name the base model (HF_MODEL), i.e. the adapter off.

vLLM picks the adapter per request, so the two layers no longer take turns on the GPU and the one-at-a-time GPU lock
of the in-process provider is not used. Prompts are rendered and tokenized here with the base model's own tokenizer
and sent as token ids, so the server sees exactly the tokens the in-process model saw (no extra BOS token, same chat
template). Greedy decoding (temperature 0), as in-process.

Settings (.env):
  VLLM_BASE_URL   default http://127.0.0.1:8000/v1; several GPUs: comma-separated URLs, one vLLM per GPU (each call
                  goes to the least busy replica; a dead replica is skipped and the call retried on another)
  VLLM_TOKENIZER  optional folder with the base model's tokenizer (default: HF_MODEL from the Hugging Face cache)
  VLLM_LORA_NAME  default prescribex  (the name given to --lora-modules when starting vLLM)
  VLLM_API_KEY    optional, if the server was started with --api-key
  VLLM_TIMEOUT    seconds per request, default 120
  HF_MODEL        the base model id; must match vLLM's --served-model-name (default: the model path it loaded)
Start the server with deploy/vllm/start_vllm.sh (WSL2).
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from .provider import _KNOWLEDGE_SYSTEM, LocalChatProvider


class ModelUnavailable(RuntimeError):
    """The model server cannot be reached or did not answer in time: the audit server answers 503 "unavailable" so
    the app shows a short note and the doctor carries on (plan T03.2)."""

log = logging.getLogger(__name__)

DEFAULT_VLLM_BASE_URL = "http://127.0.0.1:8000/v1"
DEFAULT_LORA_NAME = "prescribex"


class VLLMProvider(LocalChatProvider):
    """LocalChatProvider whose model calls go to a vLLM server (see module docstring)."""

    # The server answers requests side by side, so the knowledge questions run while the fast check runs.
    concurrent_questions = True

    def __init__(self, *, base_url: str | None = None, model: str | None = None, lora: str | None = None) -> None:
        self.base_url = (base_url or os.getenv("VLLM_BASE_URL") or DEFAULT_VLLM_BASE_URL).strip().rstrip("/")
        self.model = (model or os.getenv("HF_MODEL") or "").strip()
        if not self.model:
            raise RuntimeError("AUDIT_PROVIDER=vllm needs HF_MODEL = the base model vLLM serves")
        self.lora = (lora or os.getenv("VLLM_LORA_NAME") or DEFAULT_LORA_NAME).strip()
        self.api_key = (os.getenv("VLLM_API_KEY") or "").strip()
        # Never block the doctor (plan T03.2): one model call waits at most this long (the app also gives up on a whole
        # check after 45-120 s), and once the server is unreachable every call fails at once for VLLM_DOWN_SECONDS
        # instead of each check waiting for the network to time out.
        self.timeout = float(os.getenv("VLLM_TIMEOUT") or 60)
        self.down_seconds = float(os.getenv("VLLM_DOWN_SECONDS") or 15)
        # One or more replicas (one vLLM per GPU, same model and adapter), comma-separated in VLLM_BASE_URL.
        self.replicas = [u.strip().rstrip("/") for u in self.base_url.split(",") if u.strip()]
        self._lock = threading.Lock()
        self._inflight = {u: 0 for u in self.replicas}
        self._replica_down: dict[str, float] = {}
        self.last_output_character_count = 0
        self.last_response_text_preview = ""
        # client stays None: the parent then takes its batched in-process code paths, which here end in
        # _generate_raw_batch / _generate below and so in the server.
        self.client = None
        self._model = None
        token = (os.getenv("HF_TOKEN") or "").strip() or None
        # Server models cannot be inspected for training_config.json; AUDIT_PROMPT_MODE=finetune decides (as in .env).
        self._init_settings(token)
        from transformers import AutoTokenizer

        # VLLM_TOKENIZER: a local folder with the base model's tokenizer files (Docker: the mounted model folder);
        # default = HF_MODEL from the Hugging Face cache.
        tokenizer_source = (os.getenv("VLLM_TOKENIZER") or "").strip() or self.model
        self._tokenizer = AutoTokenizer.from_pretrained(tokenizer_source, token=token)
        self.always_prefill = not getattr(self._tokenizer, "chat_template", None)
        self._check_server()
        log.info("[vllm] %s: base=%s (layer 2), lora=%s (layer 1)", self.base_url, self.model, self.lora)

    # --- server calls -------------------------------------------------------------------------------------------

    def _pick(self, exclude: set[str]) -> str | None:
        """Least-loaded replica that is not marked down (join-shortest-queue on requests this audit server has in
        flight; ties go to the first listed). None when every replica is down."""
        now = time.monotonic()
        with self._lock:
            alive = [u for u in self.replicas if u not in exclude and now >= self._replica_down.get(u, 0.0)]
            if not alive:
                return None
            url = min(alive, key=lambda u: self._inflight[u])
            self._inflight[url] += 1
            return url

    def _request(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        """One call to a vLLM replica. Several replicas (VLLM_BASE_URL=url1,url2,...): each call goes to the least
        busy one; a replica that refuses or times out is skipped for VLLM_DOWN_SECONDS and the call is retried once on
        another replica, so one GPU failing does not fail the doctor's check (N+1 redundancy)."""
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        data = None if body is None else json.dumps(body).encode("utf-8")
        method = "GET" if body is None else "POST"
        tried: set[str] = set()
        while True:
            url = self._pick(tried)
            if url is None:
                raise ModelUnavailable(f"vLLM server not reachable at {self.base_url} (still down)")
            tried.add(url)
            req = urllib.request.Request(url + path, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:300]
                raise RuntimeError(f"vLLM server error {exc.code} on {path}: {detail}") from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                # Refused, reset or no answer within VLLM_TIMEOUT (60 s; the slowest whole section measured with 30
                # doctors at once was 22 s): that replica is down or stuck, so later calls skip it for a while
                # instead of every check waiting the full time again.
                with self._lock:
                    self._replica_down[url] = time.monotonic() + self.down_seconds
                log.warning("[vllm] replica %s unreachable (%s)", url, type(exc).__name__)
                if len(tried) >= min(2, len(self.replicas)):
                    raise ModelUnavailable(f"vLLM server not reachable at {url} ({type(exc).__name__})") from None
            finally:
                with self._lock:
                    self._inflight[url] -= 1

    def _check_server(self) -> None:
        for url in self.replicas:
            req = urllib.request.Request(url + "/models", headers={"Authorization": f"Bearer {self.api_key}"}
                                         if self.api_key else {})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as response:
                    served = {str(m.get("id", "")) for m in json.loads(response.read().decode("utf-8")).get("data", [])}
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                if len(self.replicas) == 1:
                    raise ModelUnavailable(f"vLLM server not reachable at {url} ({type(exc).__name__})") from None
                log.warning("[vllm] replica %s not reachable at start-up; it is tried again later", url)
                continue
            missing = [name for name in (self.model, self.lora) if name not in served]
            if missing:
                raise RuntimeError(
                    f"vLLM at {url} does not serve {missing} (it serves {sorted(served)}). Start it with "
                    f"--served-model-name {self.model} --lora-modules {self.lora}=<adapter folder>."
                )

    def _complete(self, model: str, token_lists: list[list[int]], max_tokens: int, stop: str | None) -> list[str]:
        body: dict[str, Any] = {
            "model": model,
            "prompt": token_lists,
            "max_tokens": max_tokens,
            "temperature": 0,
            "skip_special_tokens": True,
        }
        if stop:
            body["stop"] = [stop]
            body["include_stop_str_in_output"] = True  # as in-process: the answer keeps the stop string
        choices = sorted(self._request("/completions", body).get("choices", []), key=lambda c: c.get("index", 0))
        if len(choices) != len(token_lists):
            raise RuntimeError(f"vLLM returned {len(choices)} answers for {len(token_lists)} prompts")
        return [str(c.get("text") or "") for c in choices]

    def _ids(self, text: str) -> list[int]:
        return list(self._tokenizer(text, add_special_tokens=False)["input_ids"])

    def _chat_text(self, messages: list[dict[str, str]]) -> str:
        try:
            return self._tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
            )
        except TypeError:
            return self._tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)

    # --- the parent's model calls, sent to the server -------------------------------------------------------------

    def _generate_raw_batch(self, texts: list[str], max_tokens: int, stop: str | None = None) -> list[str]:
        """Layer 1: raw training-format prompts, adapter on."""
        return self._complete(self.lora, [self._ids(t) for t in texts], max_tokens, stop)

    def _generate(self, system: str, prompt: str, max_tokens: int, prefix: str, raw: bool = False) -> str:
        """Layer 1 (adapter on), as the in-process _generate: raw text, or the chat template with an answer prefix."""
        if raw:
            text = prompt
        elif getattr(self._tokenizer, "chat_template", None):
            messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
            try:
                text = self._chat_text(messages)
            except Exception as exc:
                if "alternate" not in str(exc):
                    raise
                text = self._chat_text([{"role": "user", "content": system + "\n\n" + prompt}])
        else:
            text = system + "\n\n" + prompt + "\n\n"
        text += prefix
        return prefix + self._complete(self.lora, [self._ids(text)], max_tokens, None)[0]

    def _answer_questions(self, questions: list[str], max_tokens: int = 60) -> list[str]:
        """YES/NO knowledge questions (e.g. dose/frequency or duration missing on a medicine line): the base model,
        adapter off, as the in-process _answer_questions, all in one request so vLLM batches them."""
        texts = []
        for question in questions:
            messages = [{"role": "system", "content": _KNOWLEDGE_SYSTEM}, {"role": "user", "content": question}]
            if not getattr(self._tokenizer, "chat_template", None):
                texts.append(_KNOWLEDGE_SYSTEM + "\n\n" + question + "\n\n")
                continue
            try:
                texts.append(self._chat_text(messages))
            except Exception as exc:
                if "alternate" not in str(exc):
                    raise
                texts.append(self._chat_text([{"role": "user", "content": _KNOWLEDGE_SYSTEM + "\n\n" + question}]))
        return self._complete(self.model, [self._ids(t) for t in texts], max_tokens, None)

    def can_review(self) -> bool:
        return True

    def review(
        self, messages: list[dict[str, str]], max_tokens: int = 300, prefix: str = '{"problems": [', stop: str = "]}"
    ) -> str:
        """Layer 2: the base model (no LoRA) in its chat format, answer started with `prefix`, stopped at `stop`."""
        text = self._chat_text(messages) + prefix
        return prefix + self._complete(self.model, [self._ids(text)], max_tokens, stop)[0]

    def audit(self, *, system: str, prompt: str, max_tokens: int) -> Any:
        # No GPU lock: the adapter is chosen per request on the server, and vLLM batches concurrent requests.
        return self._audit_locked(system=system, prompt=prompt, max_tokens=max_tokens)


__all__ = ["ModelUnavailable", "VLLMProvider"]
