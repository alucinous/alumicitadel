# Engineering references and decisions

This is a review of upstream design patterns and public interfaces, not a
dependency list or claim of compatibility. The implementations in this repository
are original, use the Python standard library, and do not import upstream code.
License identifiers below describe the reviewed repository metadata; individual
files and third-party components can have separate terms.

| Reference | License | Relevant pattern | Decision |
|---|---|---|---|
| [LangGraph](https://github.com/langchain-ai/langgraph) | MIT | Persistent state, human review and execution traces | Add bounded chronological reviewer-only task traces; retain explicit approval; no automatic resume |
| [Pydantic AI](https://github.com/pydantic/pydantic-ai) | MIT | Typed inputs, evaluations and model abstraction | Keep strict local API schemas and add disposable scenario evaluations; defer adding a framework |
| [smolagents](https://github.com/huggingface/smolagents) | Apache-2.0 | Model-neutral agents and explicit sandboxing | Learn from isolation boundaries; do not execute untrusted model-generated code |
| [Ollama](https://github.com/ollama/ollama) | MIT | Local model inventory and explicit generation API | Recheck inventory before inference; reject remote markers and ambiguous matches; keep cloud-disabled trusted daemon requirement |
| [psutil](https://github.com/giampaolo/psutil) | BSD-3-Clause | Process and system metrics | Keep existing bounded host metrics; review optional system-wide collection separately |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | MIT | Local inference on varied hardware | Consider a separate explicit adapter later; do not silently fall back to a different provider |
| [n8n](https://github.com/n8n-io/n8n) | Sustainable Use / other terms | Workflow integration and readiness interface | Use the documented local HTTP contract and independently approved tasks; do not redistribute or copy its source |
| [AutoGen](https://github.com/microsoft/autogen) | Mixed repository licensing; archived at review | Agent communication | Historical design reference only; do not integrate an archived framework |

The [Ollama inventory response definition](https://github.com/ollama/ollama/blob/main/api/types.go)
includes optional remote model and remote host metadata. Matching a name alone
does not establish that inference is local. A preflight check limits explicitly
remote entries but is not a sandbox or guarantee about the daemon's behavior.
Configure the daemon for offline operation when needed.

The separate [Local AI Toolkit](https://github.com/alucinous/local-ai-toolkit)
can diagnose default local service endpoints independently. Neither project
requires the other and neither sends diagnostic reports automatically.

## Next experiments

- Expand the [deterministic evaluation fixtures](evaluation.md) with more scenarios;
  do not use real prompts or send paid requests by default.
- Explore reviewable workflow dependency graphs with explicit independent
  authorization at each task, not automatic replay.
- Consider local resource pressure and context-length constraints separately
  from estimated token accounting.
- Design production isolation and provenance before considering untrusted plugins.

## NVIDIA catalog and tooling review

See [NVIDIA model audit](nvidia-model-audit.md) for the dated review of model
weights versus hosted trial rights, explicit local hardware planning, model
evaluation, and separate non-production hosted trial limitations. NeMo
Guardrails and Agent Toolkit are design references, not new dependencies.
