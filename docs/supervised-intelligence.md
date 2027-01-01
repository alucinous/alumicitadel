# Supervised intelligence (Beta 2 candidate)

All features are experimental, local-first and off by default where they
change model behavior. Keep the service on loopback and the daemon trusted
with cloud access disabled. No model is installed automatically.
Existing schema 1 runtime profiles and bound workspaces retain their
original meaning; export a new profile for a **new dedicated workspace**.

## 1. Task-specific routing and resource policy

The reviewer can export a schema 2 local Ollama profile from the saved
organization draft: select the Ollama backend, opt into low-memory mode,
choose the minimum available system RAM (MiB), and enter optional
`permission=model` task rules for each executing agent. Each permission
must be shared by that agent and its direct manager, and cannot be a skill.
Only explicitly named non-cloud local models are accepted. Model installation
and daemon offline settings remain operator responsibilities.

The resulting profile extends a schema 1 profile with these fields:

```json
{
  "schema": 2,
  "task_model_overrides": {
    "supervisor": {"research": "qwen2.5:3b"}
  },
  "local_resource_policy": {"min_available_ram_mib": 2048}
}
```

This is a **fragment**, not a complete profile; use the dashboard export.
The organization digest, default backend/model, global and agent allowances
and other required fields are validated by `profile-check`.

An approved task selects its exact agent/permission rule, then the agent's
default override or host default if no rule exists. A failed selected
model never switches to another provider. Skills do not use model routes.
The ledger records the selected model alias. No model chooses or modifies
its own policy. The Local AI Toolkit can offer audit-group candidates,
but the human reviewer must choose any new rule.

Schema 2 requests a 2,048-token context, 512 maximum output tokens,
thinking disabled and unload after each request. It accepts at most
1,200 UTF-8 prompt bytes (a conservative input bound, not a tokenizer or
guarantee against template truncation). Only one generation at a time in
this runtime; if busy, system available RAM is unknown or below the
configured threshold, the request fails before reserving tokens. This
check is a system-wide observation, not a memory reservation, a VRAM
measurement or a guarantee the model will fit. It cannot control other
processes or other hosts. No automatic retries or budget refunds.
Longer tasks should be split into independently approved tasks.

## 2. Independent comparison

Delegate the same input and permission separately to two different agents,
each with an independent reviewer approval. After both complete, the
reviewer selects them on the Activity panel. The comparison endpoint
returns exact agreement and result fingerprints, not raw response text.
Both tasks must be completed, have the same input and permission, distinct
recipients and independent approval evidence. Neither state is changed.
Agreement, even across different models, is not evidence of factual truth.
No second task is spawned or approved automatically.

## 3. Scoped retrieval

An agent with memory.read can use Memory search. Up to 100 most recent
visible shared/personal records are ranked using normalized word-frequency
sparse vectors and cosine similarity (including accent normalization).
The API returns up to 20 matches with record IDs, SHA-256 and bounded text
previews (the dashboard requests five). Previews may omit late matching
terms; the digest covers the full record. Scope restrictions are applied
in the database **before** ranking; reviewers cannot impersonate agents.
No new memory is written and no memory is automatically injected into
model prompts. Selected context can be supplied to a newly approved task.

The original lexical search remains a dependency-free retrieval foundation, **not**
learned semantic embeddings or a vector database. It does not infer
synonyms, truth or contradiction. Semantic retrieval requires a separate
local embedding-model evaluation and a reviewed data/compute policy.

## 4. Source ranking

Explicitly give both delegating and executing agents the
`skill.rank_sources` permission in a new organization draft. The host
only grants it to an executing agent with that permission. Submit a task
with that permission, get independent approval, and execute a JSON
description like:

```json
{"query":"coffee origin","sources":[
  {"id":"a","text":"Coffee origin is discussed here."},
  {"id":"b","text":"An unrelated synthetic passage."}
]}
```

The skill ranks up to eight supplied texts lexically, records digests
and identical-text groups, and rejects supplied digest mismatches.
Use the independent `skill.verify_evidence` for literal quote checks.
Neither tool establishes authenticity, credibility, factual correctness
or contradictions. Source text is untrusted data; no links are opened,
no model inference is made and no memory is stored by this skill.
Live external capture remains separately allowlisted and approved.

## 5. Dashboard and release limits

Only the reviewer sees active routing, comparison and operational
system-wide memory samples. Only agents with memory.read see the
Memory panel, and session reset clears visible memory/comparison data.
Existing task, mail, budget and history sections are preserved.
The six governance fixtures, local model audits and new regression tests
run independently of real inference. Beta 2 is an experimental release;
model quality mismatches remain explicit and do not promote a model.
No registry publication, automatic semantic context injection, hosted API
activation or independent production security certification is included.

For explicitly enabled local semantic and hybrid memory retrieval in schema 3 development builds, see [Semantic memory](semantic-memory.md). The lexical-only path remains unchanged.
