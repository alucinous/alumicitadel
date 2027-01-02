# Experimental semantic memory (schema 3)

Semantic retrieval finds similar meaning using dense embeddings; hybrid retrieval
combines dense and sparse lexical cosine scores (85% dense, 15% lexical).
Neither proves truth or guarantees that a top result is relevant. The default
lexical search remains fully offline without Ollama.

## Opt in safely

1. Use the unreleased development source in a separate local workspace. Keep
   existing databases, profiles, and the published Beta 2 intact.
2. Set up a trusted Ollama daemon bound to loopback with cloud disabled
   (`OLLAMA_NO_CLOUD=1`), restart it if changing settings, and check the active
   configuration. Application-level loopback and inventory checks **cannot prove**
   daemon-level offline behavior or prevent a compromised daemon from forwarding data.
3. If you choose the candidate model, explicitly download it yourself:
   `ollama pull bge-m3:567m`. Its Ollama listing is approximately 1.2 GB on
   disk (not the amount of RAM required). No subscription inference API is used;
   hardware and electricity still cost money. No download happens from AlumiCitadel.
4. In the organization editor, give only the intended execution agent both
   `memory.read` and `memory.semantic`. Save the draft. Select Local Ollama,
   low-memory mode, and semantic memory. Enter the exact installed embedding
   tag, and allocate a suitable accounting allowance (e.g. 65,536 global,
   32,768 for an eligible agent). Export the profile and organization. The
   minimum available RAM preflight is advisory, not a peak-memory guarantee.
5. Initialize a **new** workspace from the organization export, run the existing
   `profile-check` command, then serve it with that profile. Keep the profile
   for restarts. Do not replace a profile on an existing database.
6. A reviewer writes approved shared/personal records using the existing memory
   API. The eligible agent can connect to the dashboard, choose Lexical,
   Semantic, or Hybrid search, and inspect the returned previews. No additional
   task approval is required for this explicitly permissioned read-only operation;
   execution of a task and memory writes still require their existing approvals.

## Bounds and privacy

- SQL scope is applied before embedding: shared records plus that agent's own
  records only. No manager inheritance, no other agent's private records.
- The latest 12 visible records are inspected, with at most 768 UTF-8 bytes
  from the beginning of each body. Whitespace-only previews are omitted.
  This can miss older records and information later in a long record.
- One bounded batch per search, with up to 13 inputs and fixed loopback
  `/api/embed`. Exact installed tag must be unique and non-remote. Query limit:
  512 characters; result limit: 1–10; vector dimensions: 1–4096.
- Dense cosine scores range from −1 to 1; hybrid scores are weighted cosine scores, not
  probabilities. All rankings can contain low-relevance results; human review
  remains mandatory before using retrieved information as evidence.
- Vectors exist only in process memory during search: no permanent index,
  vector DB, cross-agent cache, automatic memory write or prompt injection.
  Approved records themselves remain durable in SQLite.
- Same nonblocking per-database cooperative model slot as local generation, minimum available RAM
  check, 2,048-token requested context, truncation disabled in Ollama,
  unload requested after each call. The daemon may have separate workloads.
- Reserve UTF-8 input bytes plus 64 per input before contacting Ollama;
  settle against valid reported input tokens or retain the estimate. Failed
  or interrupted work retains its reservation/estimate; no automatic release.
  This is accounting, not a hard provider-side token cap.
- No external endpoint, proxy, redirect, automatic pull, automatic fallback,
  or automatic retry. The semantic route fails closed; lexical search is a
  separate choice. No query/body/vector audit logging by the application.
  Ollama daemon administration and logs remain the operator's responsibility.

## Local synthetic acceptance

From this development source folder in PowerShell after explicitly installing the model:

```powershell
python -m tools.live_embedding_smoke --ollama-model bge-m3:567m
```

The test creates a disposable database of synthetic records, measures three original and two additional
Portuguese/cross-language queries against lexical, dense and hybrid modes,
checks isolation, budget, restart persistence and requires semantic top-1
and hybrid top-3 on every case. It reports aggregate counts and timings, not
record text or credentials. This small benchmark cannot establish broad
quality or performance on a particular user's machine. CI uses disposable
CPU-only Ollama with cloud disabled; the artifact records the actual result.
A failed quality gate does not enable or promote the model.

Sources: [Ollama embeddings API](https://docs.ollama.com/api/embed),
[Ollama BGE-M3 tags](https://ollama.com/library/bge-m3/tags),
[BAAI BGE-M3 model card (MIT, multilingual)](https://huggingface.co/BAAI/bge-m3).
The embedding weights are not distributed with AlumiCitadel.

### Initial evaluation finding
The first real CPU run ([evidence](https://github.com/alucinous/alumicitadel/actions/runs/53155924105)) passed all three dense top-1 cases, isolation and persistence, but equal-weight rank fusion passed only two of three hybrid top-3 cases. We changed the fusion to favor dense cosine, retaining the original queries and adding two new paraphrases. The acceptance gate remains strict.
