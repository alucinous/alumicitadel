# NVIDIA / Nemotron engineering audit

Reviewed 2027-01-01. This is a dated public-source engineering audit, not
a production certification, live price list or legal advice. No paid
provider, model weights, account credential, trial output or upstream code
is incorporated into AlumiCitadel.

## 1. Model and deployment decision

| Candidate | Distribution reviewed | Decision |
|---|---|---|
| [Nemotron Mini 4B](https://ollama.com/library/nemotron-mini:4b) | ~2.7 GB local Ollama artifact, English-focused; community model license | Optional baseline for small CPUs |
| [Nemotron 3 Nano 4B](https://ollama.com/library/nemotron-3-nano:4b) | ~2.8–2.9 GB local Ollama artifact; official [model card](https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Nano-4B-BF16) declares English | Primary NVIDIA local candidate; test Portuguese separately |
| [Nemotron 3 Nano 30B](https://ollama.com/library/nemotron-3-nano/tags) | ~18–24 GB for the reviewed tags; 30B total / 3B active | Defer to memory-qualified systems |
| [Nemotron 3 Super 120B](https://ollama.com/library/nemotron-3-super/tags) | ~87 GB for reviewed Q4 tag; 120B total / 12B active | Defer to suitable high-memory infrastructure |
| [Nemotron 3 Ultra](https://ollama.com/library/nemotron-3-ultra/tags) | Only a cloud tag shown in reviewed Ollama catalog; 550B total / 55B active in [official checkpoint card](https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Ultra-550B-A55B-NVFP4) | Do not route through local runtime; optional isolated hosted trial only |

Weights on disk are not total RAM or VRAM needs. MoE active parameters
describe per-token computation, not total model storage. NVIDIA's
[Ultra model card](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b/modelcard)
recommends four B200 GPUs for a single-node NVFP4 deployment; other listed
multi-GPU configurations are also substantial. The checkpoint card claims
Brazilian Portuguese; Nano 4B's card claims English. Do not infer comparative
quality from model names or vendor benchmarks. Use small explicit context
on constrained systems. Ollama's [GPU support](https://docs.ollama.com/gpu)
requires supported device capability and driver versions; older GPUs may
require CPU inference. The [Local AI Toolkit](https://github.com/alucinous/local-ai-toolkit)
has a separate offline RAM/disk planning advisory.

## 2. License and service distinction

- Read the license accompanying the exact downloaded artifact. The original
  Nano 4B card links the [NVIDIA Nemotron Open Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-nemotron-open-model-license/),
  which permits use and redistribution subject to its conditions and notices.
  The Ollama artifact includes its own license information.
- Ultra's official card identifies [OpenMDW-1.1](https://raw.githubusercontent.com/OpenMDW/OpenMDW/refs/heads/main/1.1/LICENSE.OpenMDW-1.1);
  the license permits use of model materials without a license fee subject
  to terms, including preservation of notices when distributing materials.
  It does not fund hardware, electricity or inference hosting.
- The [NVIDIA API trial terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf)
  sections 1–4 distinguish limited internal evaluation, credits and
  subscriptions; they restrict production, distribution of trial-generated
  content and submission of confidential/sensitive/personal data. They
  describe service logging and content use for product improvement, and
  prohibit unauthorized security testing. Read the current terms yourself
  before use. The [developer program FAQ](https://docs.api.nvidia.com/nim/docs/product)
  describes free prototyping and separate production arrangements.
- [NVIDIA Ultra build page](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b/build)
  advertised a free endpoint at review. This is not confirmation of any
  user's account eligibility, remaining quota, permanent free status or
  billing. The [Ollama cloud listing](https://ollama.com/library/nemotron-3-ultra)
  is a distinct hosted offering. A loopback API URL alone does not establish
  local computation. Configure trusted Ollama with
  [cloud features disabled](https://docs.ollama.com/faq) and restart it.
- AlumiCitadel does not bundle model artifacts. Its own license is not
  a substitute for the upstream artifact license or hosted service terms.

## 3. Architecture

Local organization -> independent reviewer -> bounded token reservation ->
explicit per-agent Ollama model -> final text only. No model output can execute
a tool automatically. Inventory preflight rejects missing, ambiguous,
cloud-tagged and explicitly remote entries. Empty or length-truncated final
output is rejected; reservations for failed requests remain conservative.
Neither this check nor Docker's fixed mock is a security sandbox for model
code. The operator controls and trusts the local daemon.

For the hosted Ultra **no organization routing is enabled**. The separate
`nvidia-trial` command accepts no model override, custom prompt, URL, workspace
or task. It uses the [official chat API reference](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b/apireference)
for the exact Ultra model ID, a single fixed harmless synthetic message,
non-streaming response, explicit no-thinking request, 256 requested completion
tokens, fixed HTTPS endpoint, standard TLS validation, no redirects/proxies,
no automatic retries and bounded response. Provider-reported usage, not
price or quota, is checked. Reported status does not prove model authenticity
or that the account is free. Do not distribute actual trial outputs or use
this command for load, penetration or vulnerability testing.

## 4. Acceptance

Local: install the selected model separately after reviewing the license,
restart the trusted cloud-disabled daemon, then run:

```bash
ollama pull nemotron-3-nano:4b
python -m alumicitadel audit-models --ollama-model qwen2.5:3b --ollama-model nemotron-3-nano:4b
```

Run only if hardware and disk have sufficient headroom. The audit requests a
2048-token context and 512-token output cap; no-thinking and immediate unloading
are requested for comparison. One or two explicitly selected models receive
six fixed synthetic prompts each (three English / three Portuguese). The
trusted harness simulates reviewer approval in a new disposable database
per case and uses the normal task executor, budget, and scoped permissions.
It never sends existing task, memory or database data. It reports separate
exact-match scores and elapsed time including load time; no responses are
retained in reports. The CI workflow 'Nemotron local CPU smoke' tests two
separate fixed synthetic cases on the actual Nano tag (not general quality).
Avoid an active shared daemon: the audit requests immediate model unload after
each case, which may affect other clients' loading latency. Use a dedicated
test session and run sequentially.

### Observed CPU acceptance (2027-01-01)

The [actual Linux CI run](https://github.com/alucinous/alumicitadel/actions/runs/53115514592)
at commit `3b452397efba51b98b58c0a763121ad2e2ce145f` succeeded with
Ollama 0.40.26, `nemotron-3-nano:4b` inventory ID `d94b6dfae26d`,
reported local size 2.8 GB, CPU-only disposable Docker and
`OLLAMA_NO_CLOUD=1`.

| Fixed scenario | Exact match | Reported total tokens | Elapsed time including load |
|---|---:|---:|---:|
| English single word | Passed | 32 | 4,805 ms |
| Portuguese single word | Passed | 34 | 6,027 ms |

Total: 2/2 synthetic cases, 66 provider-reported local tokens. This is evidence
of the supervised transport and the two narrow checks, not evidence of
general Portuguese support, throughput, Windows compatibility, or production
fitness. No hosted NVIDIA request was made. The full bilingual comparison is
an opt-in operator test.

### Windows operator acceptance (2027-01-01)

An operator-provided report from a Windows run of the local `audit-models`
command (schema 1) showed these results. This is manually reported acceptance,
separate from CI and not independently reproduced on the operator's machine.
Both models completed all six synthetic scenarios.

| Model | Exact matches | English | Portuguese | Reported total tokens | Elapsed sum |
|---|---:|---:|---:|---:|---:|
| `qwen2.5:3b` | 6/6 | 3/3 | 3/3 | 307 | 66.500 s |
| `nemotron-3-nano:4b` | 5/6 | 3/3 | 2/3 | 227 | 81.188 s |

All six independent synthetic runtime governance checks passed (including
approval, rejection, memory scope, budget, linked-task approval and restart).
Overall: 17/18 checks passed; the aggregate correctly returned
`requested_checks_passed: false`. The Nano `pt_select_fact` case was an exact
match failure; the report does not retain the response, so its cause
(factual selection versus output formatting) is unknown.

The requested parameters were context 2,048, maximum output 512, thinking
disabled and unload after every case. The elapsed sums include model
loading and request overhead. Token counts depend on each model's tokenizer;
this single small comparison does not establish general quality, multilingual
competence or throughput. The report does not independently establish
hardware acceleration, peak memory usage or daemon cloud configuration.
No hosted trial result is included.

**Decision:** keep the current default unchanged. Qwen is the preferred
candidate for this operator's validated Portuguese use cases; Nano remains
an experimental local alternative, not a production approval. Do not relax
the exact-match or governance gates. Next evaluation: expand Portuguese
fact selection, source grounding and structured-output cases, capture
resource usage, and distinguish cold-load latency from warm inference
before considering model routing changes.

### Extended local comparison

Append `--extended` to the original `audit-models` command to run 12 cases
per confirmed model: the original six plus three Portuguese literal
source/fact/missing-information checks and three strict JSON extraction checks.
JSON permits whitespace and key order, but rejects duplicate fields,
non-finite numbers, wrong types, extra/missing fields and wrong values.
Literal mismatches remain failures even if the expected word appears.
No response text is included. The aggregate still fails on any mismatch.

Schema 2 adds optional Ollama-reported durations (ns) and token counts,
plus best-effort OS-wide memory snapshots before/after each synthetic case.
Missing or invalid provider metrics are unknown, not zero. Memory snapshots
are not peak memory, per-process memory or VRAM and may reflect unrelated
processes or host rather than container limits. All runs still request
unload after each case; this is not a warm-throughput benchmark.
The disposable CPU Nano CI checks transport and accounting, and publishes
the separate strict quality outcome; green transport is not model approval.
No additional model is downloaded by the audit command.

Hosted: only after personally reviewing and accepting current trial terms,
verifying that the NVIDIA account is eligible and is not set up for any paid
usage, and generating a trial API key in the NVIDIA console, set
`NVIDIA_API_KEY` in a private terminal for that session. Never type or paste
a key into a chat, GitHub, config file or screenshot.

```bash
python -m alumicitadel nvidia-trial
# No confirmation -> no request; nonzero exit.
python -m alumicitadel nvidia-trial --confirm-trial
```

The positive confirmation is an operator declaration, not a programmatic
billing check. If zero-cost status cannot be confirmed, do not run it. No
real hosted endpoint is contacted by unit tests, GitHub CI or default
evaluation. Test with synthetic public data only. Do not rerun automatically
on denial, rate limits, timeouts or mismatches; check the account console.

## 5. Other NVIDIA catalog candidates

| Reference | Potential use | Decision after review |
|---|---|---|
| [Nemotron 3.5 Embed 1B](https://build.nvidia.com/nvidia/nemotron-3_5-embed-1b) | Retrieval candidate selection for memory/documents | Official BF16 card lists Linux and supported Ampere/Blackwell/Hopper GPU deployment; evaluate local compatibility and multilingual accuracy before adoption; do not send private memory to trial endpoints |
| [Nemotron 3.5 Rerank 1B](https://build.nvidia.com/nvidia/nemotron-3_5-rerank-1b) | Rank retrieved sources | Useful second-stage relevance signal, never proof of truth; trial only if eligible |
| [Nemotron OCR v2](https://build.nvidia.com/nvidia/nemotron-ocr-v2/modelcard) | Text from screenshots and structured documents | Downloadable; declared multilingual variants do not list Portuguese explicitly; separate evaluation required |
| [Nemotron 3.5 Decision 8B](https://build.nvidia.com/nvidia/nemotron-3.5-decision-8b/modelcard) | Structured classification/routing scores | Hosted preview; scores cannot authorize actions or replace policy checks |
| [Nemotron Content Safety Reasoning 4B](https://build.nvidia.com/nvidia/nemotron-content-safety-reasoning-4b) | Advisory safety checks | Hosted endpoint marked deprecated in catalog; do not depend on it |
| [NeMo Guardrails](https://github.com/NVIDIA-NeMo/Guardrails) | Explicit check pipeline, input/output and tool policy | Apache-2.0; review concepts only, no dependency/telemetry; policy must remain deterministic and enforced independently |
| [NeMo Agent Toolkit](https://github.com/NVIDIA/NeMo-Agent-Toolkit) | Profiling, evaluations, routing instrumentation | Design reference; defer heavy integrations; data path review first |

For a local-first retrieval baseline, [BAAI BGE-M3](https://ollama.com/library/bge-m3)
is a separately licensed non-NVIDIA embedding model advertised in Ollama at
about 1.2 GB and intended for multilingual retrieval. It is a comparison
candidate, not an adopted backend. Local embeddings and reranking should
never weaken scope restrictions, evidence provenance or required human review.
The NVIDIA [Embed 1B card](https://build.nvidia.com/nvidia/nemotron-3_5-embed-1b/modelcard)
and [Rerank 1B card](https://build.nvidia.com/nvidia/nemotron-3_5-rerank-1b/modelcard)
describe different interfaces and deployment/preview variants; do not assume
that a small parameter count means Ollama compatibility.

Next: operator acceptance (CPU/GPU, memory, speed and PT-BR quality),
local retrieval experiments with consent-based scoped memory and literal
source validation; only consider a hosted runtime backend under suitable
separate production terms, explicit data authorization, actual account
cost controls and independently tested transport. No automatic cloud fallback.
