# Specification review

Findings from reading `SPEC.md` against the current libraries and against the MCP Integration Hub
it should interoperate with. Each item has a recommended correction. Items marked **decision** need
the owner's answer before Milestone 1 (listed again in the [plan](../plan/milestones.md#decisions-needed)).

## Conflicts inside the specification

| # | Conflict | Recommendation |
|---|---|---|
| C1 | **Immutable dataset versions vs retention and deletion** (§9 "configurable retention", §18 "versions are immutable"). A deletion request for personal data cannot be honoured by a row that may never change. | Versions are immutable in content but purgeable as a whole. Purging keeps the version's id, checksum and metadata, deletes the case payloads, and marks dependent results `inputs_purged`. Never edit a version in place. |
| C2 | **Retrying cases vs agents with side effects** (§12 "retry only where safe", the MCP agent scenario executes a GitHub write through the hub). A worker that dies mid-case and re-runs it opens a second issue. | Every application integration declares `side_effects: none \| idempotent \| unsafe`. Unsafe cases are never re-run automatically; an interrupted one ends `UNKNOWN_OUTCOME`. Same rule the hub uses for writes. |
| C3 | **External IdP vs `api_key` in the SDK example** (§19 vs §22). CI jobs cannot do an interactive login. | Two credential types: OIDC user tokens (verified through JWKS) for people, and project-scoped API keys (stored hashed, shown once) for CI and SDK use. **Decision D3.** |
| C4 | **Experiment `FAILED` vs partial failure** (§12 lifecycle vs "do not erase completed cases"). Unclear whether one failed case fails the experiment. | `COMPLETED` = every case reached a terminal state, whatever its outcome; counts per outcome are on the experiment. `FAILED` = the experiment itself could not run (bad configuration, dataset unavailable). Gates decide what failed cases mean. |
| C5 | **Gate `INCONCLUSIVE` vs a CI exit code** (§16). CI needs a single pass/fail answer. | Exit codes: `0` passed, `1` failed, `2` inconclusive, `3` error. The GitHub Action treats `2` as failure unless the gate sets `inconclusive: allow`. |
| C6 | **"Deterministic metrics must not depend on an LLM" vs semantic similarity** (§5, §10). Embedding similarity needs a model, and the examples must run without paid credentials (§26). | Three evaluator kinds with separate contracts: deterministic (no model), model-based (embedding or judge, declared in the evaluator version), human. Offline examples use deterministic evaluators plus recorded judge outputs. **Decision D4** on a local embedding option. |
| C7 | **Repository workflow** (§28 "feature branch, never main without approval") vs an empty new repository, which needs a first commit on `main`. | The architecture documents are the first commit on `main`; every milestone after that goes through a feature branch and a pull request. **Decision D1.** |
| C8 | **Planning wording** (§26, §30) in a public repository. | Keep `SPEC.md` out of the repository (local planning file). Public docs describe the product only. **Decision D2.** |

## Missing requirements

| # | Gap | Recommendation |
|---|---|---|
| M1 | No **budget limits** for judge spend. A large dataset times several judges can cost real money with no stop. | Each experiment has a token and cost budget; the run stops scheduling new judge calls at the limit and marks the rest `SKIPPED_BUDGET`, which gates treat as missing. |
| M2 | No **evaluation of the evaluators** before release, other than calibration. | Every built-in evaluator ships with known-answer fixtures (pass, fail, edge) that run in CI. |
| M3 | **Pricing data** has no home or owner. | Prices live in a versioned pricing table (`model`, `input_per_mtok`, `output_per_mtok`, `source_url`, `effective_date`). Every cost estimate stores the pricing row it used. Values are entered by the operator; none are invented. **Decision D5.** |
| M4 | **Judge prompt injection.** The judge reads the application's output, which may contain instructions aimed at the judge. | Judge prompts wrap untrusted content in delimiters, ask for a strict JSON verdict, and the security suite includes cases that try to steer the judge. Judge-only verdicts never decide a security gate alone (§8.4 already says so). |
| M5 | **Concurrency limits per provider**, not only per worker. Two experiments can both hit one provider's rate limit. | A per-organization, per-provider concurrency limit in the database (counted leases), with provider `429` handled as a retryable judge failure with backoff. |
| M6 | **Trace correlation for MCP agents.** The hub assigns one correlation id per API request, so an agent run that makes five calls produces five unrelated ids, unless the agent sends `X-Correlation-ID`. The hub honours an incoming id (`mcp-integration-hub@557214d:src/mcp_hub/api/middleware.py`). | The MCP adapter requires the agent to send one correlation id per case. The hub's execution list filters only by status today (`.../api/v1/routes/executions.py`), so a `correlation_id` filter is needed on the hub. That hub change lands first. |
| M7 | **Data model for suite membership** when a dataset gets a new version. | A suite references a dataset and a version policy: `pinned: <version>` or `latest`. An experiment always resolves and stores the exact version. |

## Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Scope: eight milestones, five evaluator families, six adapters | A half-built breadth of features | Build depth first: deterministic + RAG retrieval + agent tool metrics + gates end to end before judges and calibration. Framework adapters (LangChain, LlamaIndex, Ragas, DeepEval) come last and stay optional. |
| Heavy, fast-moving adapter dependencies | Upgrades break the core | Adapters are extras (`evalops[ragas]`), imported lazily, each with contract tests pinned to a version range. Measured core dependencies in [technology validation](technology-validation.md). |
| DeepEval sends usage telemetry (`posthog` is a core dependency of 4.3.7) | Data leaves the deployment unexpectedly | The adapter sets the opt-out before import and documents it; a test asserts no outbound call to the telemetry host. |
| Judge non-determinism | Flaky gates | Gates on judge metrics require a minimum sample and use the calibration status; repeated judging on a sample measures variance. |
| Statistics on small samples | False confidence | Every comparison shows `n`; bootstrap intervals only above a minimum `n` (default 30), otherwise reported as "too few cases". |
