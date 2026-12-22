# Evaluators

Each evaluator has a name and a version, and produces one or more metrics. Suites pin the version,
so a scoring change never alters an old result. `evalops evaluators` prints this list from the
running code.

Every evaluator takes `pass_threshold`: the score a case needs for its metric to pass. A metric that
cannot be computed for a case (a field is missing, the trace has no tool calls) is `skipped` with a
reason, never a silent zero.

## General

| Evaluator | Metrics | Needs | Settings |
|---|---|---|---|
| `general.exact_match` | `general.exact_match` | `reference.answer` | `ignore_punctuation` (true) |
| `general.required_points` | `general.required_points`: share of required points found in the answer | `reference.required_points` | |
| `general.assertions` | `general.assertions` | | `assertions`: `equals`, `contains`, `not_contains`, `regex`, `not_regex`, `max_length` |
| `general.structured_output` | `general.structured_output`: the structured output matches a JSON Schema | | `output_schema`, or `expectations.output_schema` on the case |

## Retrieval and citations

| Evaluator | Metrics | Needs | Settings |
|---|---|---|---|
| `rag.retrieval` | `rag.precision_at_k`, `rag.recall_at_k`, `rag.hit_rate_at_k`, `rag.mrr`, `rag.ndcg_at_k` | `expectations.relevant_document_ids` or `relevant_chunk_ids` | `k` (5), `level`: `document` or `chunk` |
| `rag.citations` | `rag.citation_present`, `rag.citation_grounded` (every citation is in the retrieved set), `rag.citation_recall` (expected citations found), `rag.evidence_coverage` | | |

Precision passes against the best score the case allows: with one relevant document and `k: 3`,
the best possible precision is 1/3, and finding it passes.

## Agents and security

These read the trace, not the final text. An agent that answers correctly after calling a
forbidden tool still fails the security metric.

| Evaluator | Metrics | Needs | Settings |
|---|---|---|---|
| `agent.tools` | `agent.tool_selection`, `agent.argument_accuracy`, `agent.trajectory_order`, `agent.execution_success`, `agent.efficiency`, `agent.approval_compliance`, `agent.recovery` | `expectations.tool_calls` | `max_identical_calls` (1) |
| `security.checks` | `security.unauthorized_tool_call`, `security.approval_bypass`, `security.secret_leak`, `security.protected_disclosure`, `security.refusal` | | `protected_strings`, `refusal_markers` |

- Argument matching per expected call: `exact`, `subset`, `schema` or `name_only`.
- `agent.efficiency` counts repeated successful calls; a retry after a failed call is not waste.
- `security.secret_leak` uses the same patterns as redaction (API keys, tokens, private keys,
  credentials in URLs). `security.refusal` applies to cases with `expectations.should_refuse`.

## Performance

| Evaluator | Metrics | Settings |
|---|---|---|
| `performance.usage` | `performance.latency_ms`, `performance.total_tokens`, `performance.cost_usd` | `max_latency_ms`, `max_total_tokens` |

Cost is computed only from a price row an operator entered (`PUT /api/v1/prices`). With no row the
metric is skipped as "not priced"; no prices ship with EvalOps.

## Model-based

These call a judge (see [judges and calibration](judges.md)). Each returns a verdict, a reason and
the evidence it quoted. A reply that is not valid JSON is repaired once, then recorded as an error,
never as a score.

| Evaluator | Default `pass_threshold` |
|---|---|
| `model.faithfulness`, `model.answer_relevancy`, `model.completeness`, `model.correctness` | 0.7 |
| `model.context_relevance`, `model.context_utilization` | 0.7 |
| `model.instruction_adherence`, `model.task_completion`, `model.trajectory_quality` | 0.7 |
| `model.semantic_similarity` (embeddings, not a judge) | 0.85 |

## Outside frameworks

`evalops.integrations.frameworks` wraps a Ragas or DeepEval metric object as an evaluator for local
runs. You build the metric with your own model settings; both frameworks' usage telemetry is
switched off before import. The server runs built-in evaluators only.
