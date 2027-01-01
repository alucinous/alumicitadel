# Supervised skill catalog

Development preview 0.1.0b3.dev2 expands the three existing deterministic skills to nine offline built-ins, plus optional host-allowlisted HTTPS capture. There is no dynamic discovery or plugin installation. The code uses the standard library, not an LLM, and does not spend model tokens. The optional capture skill has separate network effects and is not part of the expansion.

## Use

1. Create or edit an organization draft. Add the exact desired skill permission to both the delegating manager and direct report. Export the organization and select it in a new dedicated workspace. An active organization's capabilities cannot be expanded by editing its draft.
2. Connect as the manager; the Skills panel lists eligible registered skills with example descriptions. A reviewer can inspect registered but unassigned skills. Worker sessions can see their own eligible skills and eligible direct reports, not unrelated assignments.
3. Delegate a task using the exact skill permission and the example's JSON as its description. A separate human reviewer must approve the task, then the assigned worker runs it. In a supervised plan, each individual task still requires independent approval.
4. Inspect the result. `completed` means the skill returned a report, not that evidence was independently verified or the operation approved. All reports use supplied data only. Do not submit secrets; the input and result persist in the local task database.

Authenticated POST `/skills/catalog` takes an empty JSON object. It returns descriptions, effect category, template example (when available), and eligible recipients for that session. It cannot activate permissions. Unknown or custom names are not automatically loaded. Host-registered custom callables are described as host-defined; they receive no built-in safety claim.

## New contracts

All six accept a JSON object as the task description (max 16,384 UTF-8 bytes), reject extra/missing fields and duplicate JSON keys, and return a JSON report with schema 1. Identifiers are 1–64 ASCII letters, digits, hyphens or underscores. Digest references are lowercase SHA-256 hex (64 characters) or null. A supplied digest is only a reference, not proof that the evidence exists or is authentic.

| Permission | Input and bounds | Result |
| --- | --- | --- |
| `skill.research_triage` | 1–32 requirements and 1–32 uniquely identified candidates; supplied origin/license/digest or null, and a list of reported fitting requirement IDs | Missing metadata, unaddressed requirements, ready-for-review flag only; no search or licensing conclusion |
| `skill.verification_gate` | 1–32 expected check IDs; 0–32 unique reported observations using pass/fail/not_run and digest or null | Expected checks including missing ones; pass without digest is incomplete, unexpected checks rejected |
| `skill.requirements_trace` | 1–32 requirements, each with explicit nonempty expected checks, max 64 globally unique checks; 0–64 observations mapped to their requirement | Incomplete expected checks per requirement, no cross-requirement attribution or automatic approval |
| `skill.compare_texts` | Two UTF-8 texts, each at most 12,000 bytes (overall input limit still applies) | Exact SHA-256/equality and Jaccard overlap of casefolded unique word tokens; null overlap for empty token union; not semantic equivalence |
| `skill.numeric_summary` | 1–256 decimal JSON numbers, magnitude at most 10^12, at most six fractional places, bounded decimal representation | Count, min, max, total, median and mean; numeric results returned as decimal strings, mean rounded half-even to six places |
| `skill.csv_profile` | CSV text max 12,000 bytes; unique nonblank headers (1–32), up to 256 data rows with equal field count; headers max 128 bytes, cells max 2,048 bytes | Counts of rows/columns and missing (empty/whitespace) cells per header; no formula evaluation or data-cell output |

Examples:

```json
{"requirements":["offline"],"candidates":[{"id":"candidate1","origin":null,"license":null,"evidence_sha256":null,"reported_fit":[]}]}
```

```json
{"expected":["unit","integration"],"observations":[{"id":"unit","status":"not_run","evidence_sha256":null}]}
```

```json
{"requirements":[{"id":"r1","expected_checks":["c1","c2"]}],"observations":[]}
```

```json
{"first":"alpha beta","second":"beta gamma"}
```

```json
{"values":[1,2,3.5]}
```

```json
{"csv":"name,value\nA,1\nB,\n"}
```

Before approving a verification or trace report, the reviewer must inspect actual check execution and independently validate evidence references. The skill intentionally never executes a command, validates an arbitrary URL, opens a file, trusts a model-produced claim or automatically stores a report in agent memory.

## Security and compatibility

- All new callable names are selected in trusted application code. Effect labels are documentation, not enforcement; the six functions themselves implement no external I/O.
- Agent task execution requires both the existing organizational delegation rules and the runtime permission grant, an independently approved task, assigned recipient and existing lease. Plan eligibility uses the same registered names. No fallback to model execution for unknown skills.
- Existing presets and profiles are unchanged. The catalog operation is a read-only host grant and does not extend the active task permission set. Unassigned new skills remain unavailable to agents until configured.
- No upstream skills or third-party code were imported. See the [upstream audit](repository-skills-audit.md) for source revisions and decisions.
