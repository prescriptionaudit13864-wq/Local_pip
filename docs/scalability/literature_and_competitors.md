# How others spread the load, what goes wrong for them, and what PrescribeX takes from it

Owner: Tanim · 7 Dec 2026 · companion to `population_study.md`. Evidence grades: **A** = peer-reviewed, top venue
(Q1 journal, or CORE A* systems conference: OSDI, SOSP, NSDI, FAST, MLSys, NeurIPS, ICLR — systems research publishes
in these conferences, not journals); **B** = peer-reviewed, other venue; **G** = grey literature (vendor documentation,
incident write-ups, case studies, preprints): used only for *what happened*, never for effect sizes.

## 1. Serving techniques (the research base)

| # | Technique | Source (grade) | Main evidence | Does PrescribeX use it? | Lesson for us |
|---|---|---|---|---|---|
| 1 | Paged KV cache | Kwon et al., *PagedAttention / vLLM*, SOSP 2023 (A) | 2–4× throughput vs earlier systems at the same latency | **Yes** (vLLM 0.34) | Concurrency is limited by KV-cache memory, not compute — confirmed by our FP8 result (6.4× more KV, 49 → 0 preemptions) |
| 2 | Continuous (iteration-level) batching | Yu et al., *Orca*, OSDI 2022 (A) | Requests join/leave the batch every step | **Yes** (in vLLM) | Why one GPU serves many doctors at once |
| 3 | Chunked prefill, stall-free batching | Agrawal et al., *Sarathi-Serve*, OSDI 2024 (A) | Up to 2.6× capacity (Mistral-7B, 1×A100) under latency SLOs | Default in vLLM; not tuned | Our requests are **prefill-heavy** (long rule/knowledge prompt, short JSON answer): tune `--max-num-batched-tokens` next |
| 4 | Goodput = requests/s that meet the SLO | Zhong et al., *DistServe*, OSDI 2024 (A) | 7.4× more requests or 12.6× tighter SLO by separating prefill and decode | Metric adopted | We report **share of sections answered within the SLO**, not only averages |
| 5 | Prefix caching (RadixAttention) | Zheng et al., *SGLang*, NeurIPS 2024 (A) | Large speed-ups when prompts share prefixes | **Yes** (vLLM prefix cache, on) | Our prompts share long fixed rule text; hit rate measured in the load test |
| 6 | Prefix-aware routing across GPUs | Srivatsa et al., *Preble*, ICLR 2025 (A) | 1.5–14.5× lower mean, 2–10× lower p99 latency vs round-robin systems | Simulated (`sticky`) | Send requests to the GPU that already holds the prefix, but **break affinity when that GPU is busy** |
| 7 | Live migration and priorities across instances | Sun et al., *Llumnix*, OSDI 2024 (A) | Tail latency ↓ ~10×, high-priority requests 1.5× faster, 36% cost saving | Not yet | Priorities matter: layer 1 (fast check) before layer 2 (reviewer) when overloaded |
| 8 | Many LoRA adapters on one base model | Sheng et al., *S-LoRA*, MLSys 2024 (A) | Thousands of adapters, up to 4× throughput vs naive vLLM LoRA | One adapter now | Country- or specialty-specific adapters can share one GPU base model (global product) |
| 9 | Overload: prediction-based early rejection | Qin et al., *Mooncake* (Kimi), FAST 2025, best paper (A) | +75% requests on real traffic; **naive rejection made load oscillate** | Added (`AUDIT_SHED_REVIEW_ABOVE`) | Shed load early and smoothly; measure for oscillation |
| 10 | Simulator calibrated on one device | Agrawal et al., *Vidur*, MLSys 2024 (A) | Predicts serving latency within a few % to plan large deployments | **Yes** (`benchmark/capacity_sim.py`) | Plan 500–1,000 doctors from one-GPU measurements, then check the simulator against measured runs |
| 11 | Open vs closed load generators | Schroeder, Wierman, Harchol-Balter, NSDI 2006 (A) | Closed-loop tests can under-state response times by large factors at the same load | **Yes** (new open-loop test) | Our earlier tests were closed-loop; the new test offers a fixed arrival rate |

## 2. Products and services: how they scale and what went wrong

| Who | What they do for load | Hardship on record (grade) | Lesson for PrescribeX |
|---|---|---|---|
| **OpenAI** (API behind many clinical tools) | Very large Kubernetes GPU fleets | 11 Dec 2024: a new telemetry service overloaded the Kubernetes control plane; API and ChatGPT unavailable ~4 h; recovery blocked because the fix needed the broken control plane (OpenAI status write-up, G) | A cloud dependency can fail completely. Keep the **never-block** design (answer within 4 s, "not available" at once) and keep model serving separate from management tooling |
| **Microsoft Azure OpenAI** (used by EHR vendors) | Quotas; reserved capacity (PTU) with **spillover** to pay-as-you-go | 429 "too many requests" when the quota is reached, even at low average use if requests are bursty; spillover adds latency (Microsoft docs, G) | Bursts, not averages, break services. Our audit server answers "pending" with `retry_after_seconds` rather than failing; plan capacity on the **peak minute** |
| **Nuance/Microsoft DAX (Dragon) Copilot** — ambient AI scribe, ~62% of Epic hospitals use an ambient AI tool | Cloud service | May 2025 service interruption: recordings and transcripts failed to upload (Vanderbilt notice, G) | Even market leaders have outages; the doctor's work must be saved independently of the AI (our design: saving never waits for the model) |
| **OpenEvidence** — clinical Q&A for ~950k clinicians | Hybrid cloud on a serverless web platform; compute cost watched closely at 1,000× growth (vendor case study, G) | ~1 M consultations/day in 2026 (company figures, G; JAMA Netw study: 271 M queries, 952k clinicians) | Demand can outgrow plans fast; **cost per check** must stay low and measured |
| **MedAware** — ML prescription-error alerts (closest product to ours) | Hosted alerting next to the EHR | Retrospective study: 68% of its alerts were not raised by existing rule-based CDS; 92% accurate on chart review (Rozenblum et al., Jt Comm J Qual Patient Saf 2020, B) | Value comes from errors rules miss — supports PrescribeX's "model decides" design; alert accuracy must be shown on real data |
| **Medi-Span / First Databank** — drug knowledge APIs | Licensed APIs, CE-marked (Medi-Span) | US NLM discontinued its free drug-interaction API in Jan 2024 (G) | Do not depend on free external knowledge APIs without a service agreement; keep our knowledge files local and versioned |
| **Hospital on-premise LLMs** (Bonn radiology; Hokkaido LLENS; Epic-integrated assistant in Europe) | One local server, vLLM, 8 datacenter GPUs | Bonn: one 8×A100 server for >10,000 staff, stable in a 22-radiologist pilot (preprint, G); PLOS Digit Health 2025: 1,028 users, 14,910 conversations in 5 months (B) | **On-premise is a recognised pattern** for privacy; one server can cover a large organisation when use is intermittent — but those are chat tools, not checks on every prescription section |
| **llm-d / Kubernetes Gateway API Inference Extension** (Red Hat, Google and others) | Router that picks the GPU by cached prefix **and** queue length | Plain round-robin scatters related requests and misses the cache (Red Hat docs, G) | Implemented the load-aware part (least-loaded + failover) in our provider; prefix-aware routing simulated |

## 3. Health-specific evidence on speed and scale

- **Speed is what clinicians value most** in decision support — "Speed is everything", first of the Ten
  Commandments (Bates et al., JAMIA 2003, A). Our SLO for one section is therefore strict (both layers within 10 s;
  first reply within 4 s).
- **Throughput tricks can cost accuracy.** Packing many clinical tasks into one prompt cut cost up to 17× but accuracy
  fell, sometimes unpredictably, as prompts grew (Klang et al., npj Digital Medicine 2024, A). Every speed setting we
  adopt must be re-checked for missed alerts (we did this for FP8 and rejected the FP8 KV cache, which lost alerts).
- **LLMs as medication-safety support work best as a co-pilot**: 1.5× more serious errors found with pharmacist +
  LLM than pharmacist alone, 16 specialties (Ong et al., Cell Reports Medicine 2025, A).
- **Bangladesh workload is extreme**: mean primary-care consultation ~48 s, >90 consultations/doctor/day (Irving et al.,
  BMJ Open 2017, systematic review of 67 countries, A). Our capacity plan therefore includes a "high" scenario of 90
  prescriptions per doctor per day; the pilot plan assumed 30.

## 4. What we take into PrescribeX (now, next, later)

| When | Change | Status |
|---|---|---|
| Now | Open-loop load test with Poisson arrivals (`benchmark/population_load.py`) | Done, results in `population_study.md` |
| Now | Several GPUs: least-loaded routing + failover in the vLLM provider (`VLLM_BASE_URL=url1,url2`) | Done; `benchmark/replica_router_check.py` PASS |
| Now | Graceful degradation: skip layer 2 under overload, keep layer 1 fast (`AUDIT_SHED_REVIEW_ABOVE`) | Done, off by default; tested in the burst run |
| Now | Monitoring fields: checks in progress, reviews skipped (in `/health`) | Done; feeds T04.2 |
| Next (T04.1–T04.2) | Docker Compose with N+1 GPUs, health checks, Prometheus scrape of vLLM `/metrics` | Planned |
| Next | Tune chunked prefill (`--max-num-batched-tokens`) for prefill-heavy prompts; re-check alerts | Planned |
| Later (multi-site) | Prefix-aware routing (llm-d style), priorities (layer 1 first), per-country LoRA adapters | Design only |

## 5. A note on the patent goal

The serving techniques above are published and open source; they are prior art and cannot be claimed. What may be
new is the *clinical method*: section-by-section live auditing while the prescription is written, the two-layer
design (fine-tuned fast check + same base model as clinical reviewer, adapter switched per request on one shared
copy of the weights), and the "never block the doctor" contract. Before any public talk or paper on these points,
ask the institution's technology-transfer office for a prior-art search and a provisional US filing (a provisional
application keeps the priority date for 12 months). This is not legal advice.

## References

1. Kwon W, et al. Efficient memory management for large language model serving with PagedAttention. SOSP 2023. doi:10.1145/3600006.3613165
2. Yu G-I, et al. Orca: a distributed serving system for transformer-based generative models. OSDI 2022.
3. Agrawal A, et al. Taming throughput-latency tradeoff in LLM inference with Sarathi-Serve. OSDI 2024. https://www.usenix.org/conference/osdi24/presentation/agrawal
4. Zhong Y, et al. DistServe: disaggregating prefill and decoding for goodput-optimized LLM serving. OSDI 2024. https://www.usenix.org/conference/osdi24/presentation/zhong-yinmin
5. Zheng L, et al. SGLang: efficient execution of structured language model programs. NeurIPS 2024.
6. Srivatsa V, et al. Preble: efficient distributed prompt scheduling for LLM serving. ICLR 2025. https://proceedings.iclr.cc/paper_files/paper/2025/hash/5bc342f48de8264779952fac378f96dc-Abstract-Conference.html
7. Sun B, et al. Llumnix: dynamic scheduling for large language model serving. OSDI 2024. https://www.usenix.org/conference/osdi24/presentation/sun-biao
8. Sheng Y, et al. S-LoRA: serving thousands of concurrent LoRA adapters. MLSys 2024. https://arxiv.org/abs/2311.03285
9. Qin R, et al. Mooncake: a KVCache-centric disaggregated architecture for LLM serving. FAST 2025. https://arxiv.org/abs/2407.00079
10. Agrawal A, et al. Vidur: a large-scale simulation framework for LLM inference. MLSys 2024.
11. Schroeder B, Wierman A, Harchol-Balter M. Open versus closed: a cautionary tale. NSDI 2006. https://www.usenix.org/legacy/event/nsdi06/tech/schroeder.html
12. Bates DW, et al. Ten commandments for effective clinical decision support. JAMIA 2003;10(6):523–530. doi:10.1197/jamia.M1370
13. Klang E, et al. A strategy for cost-effective large language model use at health system-scale. npj Digit Med 2024. doi:10.1038/s41746-024-01315-1
14. Ong et al. Large language model as clinical decision support system augments medication safety in 16 clinical specialties. Cell Rep Med 2025. https://pmc.ncbi.nlm.nih.gov/articles/PMC12629785
15. Irving G, et al. International variations in primary care physician consultation time: a systematic review of 67 countries. BMJ Open 2017. https://pmc.ncbi.nlm.nih.gov/articles/5695512
16. Rozenblum R, et al. Using a machine learning system to identify and prevent medication prescribing errors. Jt Comm J Qual Patient Saf 2020. https://pubmed.ncbi.nlm.nih.gov/31786147/
17. OpenAI. API, ChatGPT & Sora facing issues — incident write-up, 11 Dec 2024. https://status.openai.com/incidents/ctrsv3lwd797/write-up
18. Microsoft. Azure OpenAI quotas and spillover traffic management (docs). https://learn.microsoft.com/azure/foundry/openai/how-to/quota ; https://learn.microsoft.com/en-au/Azure/foundry/openai/how-to/spillover-traffic-management
19. Vanderbilt University Medical Center. DAX Copilot service interruption resolved, 27 May 2025. https://news.vumc.org/2025/05/27/dax-copilot-service-interruption-resolved/
20. Vercel. How OpenEvidence scales medical search for doctors (case study). https://vercel.com/blog/how-openevidence-scales-medical-search-for-doctors
21. Red Hat Developer. Getting started with llm-d for distributed AI inference, Aug 2025. https://developers.redhat.com/articles/2025/08/19/getting-started-llm-d-distributed-ai-inference
22. Secure on-premise deployment of open-weights LLMs in radiology (Bonn), preprint 2026. https://arxiv.org/abs/2604.22768
