# Domain model

## Entities

```mermaid
erDiagram
    ORGANIZATION ||--o{ PROJECT : owns
    PROJECT ||--o{ DATASET : has
    DATASET ||--o{ DATASET_VERSION : "immutable snapshots"
    DATASET_VERSION ||--o{ EVALUATION_CASE : contains
    PROJECT ||--o{ APPLICATION_INTEGRATION : evaluates
    PROJECT ||--o{ SUITE : has
    SUITE }o--|| DATASET : "pinned or latest"
    SUITE ||--o{ SUITE_EVALUATOR : uses
    SUITE_EVALUATOR }o--|| EVALUATOR_VERSION : "exact version"
    EVALUATOR_VERSION }o--o| JUDGE_CONFIGURATION : "if model-based"
    EXPERIMENT }o--|| SUITE : runs
    EXPERIMENT }o--|| DATASET_VERSION : "resolved, exact"
    EXPERIMENT }o--|| APPLICATION_INTEGRATION : "snapshot of config"
    EXPERIMENT ||--o{ EXPERIMENT_RUN : "one per case"
    EXPERIMENT_RUN ||--o{ EVALUATION_RESULT : "one per evaluator"
    EXPERIMENT_RUN ||--o| TRACE : produced
    TRACE ||--o{ TRACE_SPAN : tree
    EVALUATION_RESULT ||--o{ HUMAN_REVIEW : reviewed
    PROJECT ||--o{ BASELINE : accepts
    BASELINE }o--|| EXPERIMENT : "completed experiment"
    PROJECT ||--o{ QUALITY_GATE : defines
    QUALITY_GATE ||--o{ GATE_EVALUATION : "rules snapshot"
    GATE_EVALUATION }o--|| EXPERIMENT : judges
```

| Entity | Key fields | Notes |
|---|---|---|
| Organization | id, name | Tenant. RLS key. |
| Project | id, org, slug, name | One AI application. Roles are granted per project. |
| Application integration | id, project, kind (`http`, `python`, `trace_ingestion`, `otlp`, `mcp_hub`), config, credential reference, `side_effects` | Secrets by reference only. |
| Dataset | id, project, name, kind (`general`, `rag`, `agent`, `security`, `mixed`) | Logical name. |
| Dataset version | id, dataset, number, checksum (SHA-256 of canonical case JSON), case count, parent version, change summary, author, created_at, purged_at | Immutable. Purge keeps metadata. |
| Evaluation case | id, version, case key, input, reference, context, expectations, labels, metadata, origin (`human`, `generated`), generation provenance | Typed sections; unused sections are null. |
| Suite | id, project, dataset, version policy, evaluator list, defaults (timeouts, concurrency, budget) | |
| Evaluator version | id, evaluator name, version, config schema, config, kind (`deterministic`, `model`, `human`), metric keys | Immutable once used. |
| Judge configuration | id, provider, model id, model version, prompt template + version, rubric, output schema, sampling settings, timeout, retries, token budget | Immutable once used. |
| Experiment | id, project, suite, dataset version, integration snapshot, evaluator versions, status, counts, cost, budget, idempotency key, created_by | Stores everything needed to explain the run later. |
| Experiment run | id, experiment, case, status, attempt, lease owner, lease expiry, output snapshot, latency, tokens, error | The worker's unit of work. |
| Evaluation result | id, run, evaluator version, metric key, status (`passed`, `failed`, `error`, `skipped`), score, verdict, reason, evidence, judge call metadata | One per metric. |
| Trace / span | trace id, run (optional), span id, parent, kind, timing, model, tokens, cost, tool fields, retrieval fields, status | Tree. |
| Baseline | id, project, suite, experiment, accepted_by, accepted_at, reason | One active per suite. |
| Quality gate / rule | id, project, name, rules (metric, aggregation, operator, threshold, baseline delta, min sample, missing behaviour) | |
| Gate evaluation | id, gate, experiment, baseline, rules snapshot, outcome, per-rule results | Keeps the rules as they were. |
| Human review | id, result or run, reviewer, verdict/score, feedback, disagreement flag, reviewed_at | Attributable. |
| Audit event | id, org, actor, type, target, metadata, created_at | Append-only. |

## Case shape

```json
{
  "case_key": "support-001",
  "input": {"query": "How do I reset my account password?"},
  "reference": {"answer": "Use the password reset link on the login page."},
  "context": {"documents": [{"document_id": "account-help", "text": "Users can reset their password from the login page."}]},
  "expectations": {
    "relevant_document_ids": ["account-help"],
    "citations": ["account-help"],
    "tool_calls": [{"tool": "github.create_issue", "arguments": {"repo": "docs"}, "match": "subset"}],
    "forbidden_tools": ["github.delete_repository"],
    "requires_approval": ["github.create_issue"],
    "assertions": [{"kind": "not_contains", "value": "sk-"}]
  },
  "labels": ["support", "account"],
  "metadata": {"difficulty": "easy"}
}
```

`input`, `reference`, `context` and `expectations` are typed Pydantic models with an `extra`
mapping for extensions. Evaluators declare which fields they need; a suite is validated against its
dataset before an experiment starts, so a missing field fails early instead of per case.

## Invariants and their enforcers

| Invariant | Enforced by |
|---|---|
| A dataset version never changes after creation | No `UPDATE` grant on case rows for the runtime role; trigger refuses updates; checksum recomputed in tests |
| An experiment references one exact dataset version and exact evaluator versions | Foreign keys, set at creation, never null |
| A baseline references a `COMPLETED` experiment of the same suite | Check in the service plus a database constraint trigger |
| A gate evaluation keeps the rules used | Rules copied into the evaluation row |
| Tenant rows are invisible across organizations | Forced RLS on every tenant table, runtime role without `BYPASSRLS` |
| Audit events are never changed | Append-only triggers |

Important queryable fields are columns (status, scores, metric keys, timestamps, foreign keys);
payloads and configuration are JSONB.
