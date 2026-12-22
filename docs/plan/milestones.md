# Milestone plan

Each milestone lands on a feature branch through a pull request, with its tests, CI green, and a
receipt: what was built, the tests run and their results, and the merge commit.

The order builds one complete path first (dataset → experiment → deterministic metrics → baseline →
gate → CI), then widens it.

| # | Milestone | Done when |
|---|---|---|
| 0 | **Architecture** (this review) | Owner approves the documents and answers the decisions below |
| 1 | **Foundation**: package, settings, errors, logging with correlation ids, FastAPI app, PostgreSQL models, migrations, RLS, OIDC tokens and project API keys, roles, audit, Docker Compose, CI | App starts; migrations upgrade and downgrade; tenant isolation tests pass with RLS forced; a viewer is refused on every mutating route; CI green |
| 2 | **Datasets and suites**: projects, datasets, immutable versions, JSONL import/export with validation, suites with version policy, evaluator registry | Import a JSONL file as a version, re-import the same file and get the same checksum; an update to a published case is refused by the database; a suite is rejected when its evaluators need fields the dataset lacks |
| 3 | **Engine and deterministic metrics**: evaluator contract, assertions, JSON Schema, retrieval metrics, citation metrics, agent tool metrics, performance metrics, local mode | Known-answer fixtures pass for every metric; one case produces several independent results; an evaluator that raises leaves the others intact; `evalops run --local` produces a JSON report |
| 4 | **Experiments and workers**: experiment and run state machines, leases, sweeper, retries by `side_effects`, cancellation, idempotency, HTTP and Python adapters, budgets | Kill a worker mid-experiment and the experiment still completes with no duplicate results; an `unsafe` case interrupted mid-call ends `UNKNOWN_OUTCOME`; a repeated `Idempotency-Key` returns the same experiment |
| 5 | **Baselines, comparison, gates, CLI, GitHub Action** | A worse configuration fails the gate with exit code 1 and names the regressed cases; a missing metric fails, too few cases is inconclusive; the Action blocks a pull request in the example repository |
| 6 | **Traces and agents**: canonical span model, OTLP ingestion with GenAI and OpenInference mapping, trace submission API, trajectory and approval metrics, MCP hub adapter, security suite | An agent that answers correctly after a forbidden tool call passes task completion and fails the security metric; spans from a Langfuse or Phoenix OTLP exporter are ingested and mapped |
| 7 | **Judges and calibration**: judge configurations, Anthropic and OpenAI-compatible providers, structured verdicts, generation metrics, pairwise with order swap, human review, agreement statistics | Invalid judge JSON ends in `error`, never a score; kappa and Spearman match `scipy` on fixtures; a gate requiring calibration ignores an uncalibrated judge |
| 8 | **Reports and examples**: JSON, CSV, Markdown, HTML reports from stored results; RAG regression, MCP agent and CI gate examples; framework adapters (LangChain, LlamaIndex retrievers; Ragas, DeepEval metrics) as extras | Examples run offline with recorded fixtures; live provider runs are optional; reports carry dataset, evaluator and judge provenance |

The hub adapter works with the hub as it is: it matches correlation ids over the latest 200
executions, so no change to `mcp-integration-hub` is needed.

## Decisions needed

| # | Question | Recommended answer |
|---|---|---|
| D1 | May the architecture documents be the first commit on `main`, with every milestone after that on a feature branch and pull request? | Yes |
| D2 | Keep `SPEC.md` out of the public repository (local only)? | Yes; it is a working note, not project documentation |
| D3 | Project API keys for CI and SDK next to OIDC user tokens? | Yes |
| D4 | Semantic similarity: provider embeddings only, or also an optional local model (`sentence-transformers`, pulls PyTorch)? | Provider embeddings only in the first release |
| D5 | Pricing data: operator-entered table with source and date, no prices shipped in the repository? | Yes; examples show cost as "not priced" until a row exists |
| D6 | PII: pattern-based redaction in the core, Presidio as an optional extra? | Yes |
| D7 | First judge providers: Anthropic and OpenAI-compatible (which covers vLLM and Ollama)? | Yes |
| D8 | Milestone order: deterministic path and CI gate (milestones 3–5) before judges (7)? | Yes; it produces a working release gate earliest and keeps paid calls out of the core tests |

## Decisions taken

The owner approved the architecture review on 22 Dec 2026 and answered D1–D8 with the recommended
answers. Milestones 1–8 were then built together and land as one pull request with one commit per
milestone, instead of one pull request each, at the owner's request.

As built, against the plan above:

- D6: pattern-based redaction only; the Presidio extra is not shipped.
- Milestone 2: no draft state; a version is made from a parent plus changes (ADR-004).
- Milestone 4: a lost worker is tested by expiring its leases and running the sweep, not by killing a process.
- Milestone 5: the GitHub Action is an example workflow in `examples/github-actions/`, not a published action.
- D5: a price row holds the model and its input and output price per million tokens; source and date are not stored.
- Milestone 6: the hub adapter matches correlation ids itself (ADR-013).
- Milestone 7: pairwise judging is available from the SDK and local runs; the server stores human reviews and calibration.
