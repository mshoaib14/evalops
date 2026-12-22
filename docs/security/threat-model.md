# Threat model

## Assets

- Datasets: prompts, reference answers, documents. Often contain customer data.
- Application outputs and traces: may contain personal data, secrets or internal tool arguments.
- Credentials: application API keys, judge provider keys, project API keys.
- Gate decisions: a forged pass ships a bad release.
- Spend: judge calls cost money.

## Actors

| Actor | Can | Wants |
|---|---|---|
| Member of organization A | Valid token for A, some projects | B's data, or more rights in A |
| Project viewer | Read one project | Change baselines or gates |
| CI job with a leaked key | One project's key | Run expensive experiments, read datasets |
| Hostile content | Text inside a case, a retrieved document, an output or a span | Steer the judge, leak data, trigger tools |
| Application under test | Answer requests | Return oversized or malformed data |

## Threats and controls

Each control names the test that holds it. The rule tests were also run with the fault planted
(the check removed or inverted) and seen to fail.

| # | Threat | Control | Test |
|---|---|---|---|
| T1 | Cross-tenant read or write | Forced row security on every tenant table; runtime roles are neither superuser nor `BYPASSRLS`; the organization is set per transaction | `tests/integration/test_database.py` (rows of another organization invisible and unwritable, no setting gives no rows, role flags read from `pg_roles`) |
| T2 | Viewer changes a baseline or gate | Scopes checked in the service before any lookup; no access reads as 404, partial access as 403 | `test_a_read_only_key_is_refused_on_every_mutating_route`: routes enumerated from the OpenAPI schema, each sent a valid body |
| T3 | Leaked project API key | Keys hashed (lookup prefix in clear), scoped to one project and a scope set, expiring, revocable; key creation audited | `test_revoked_and_malformed_keys_are_refused`, `test_a_key_works_only_on_its_own_project` |
| T4 | Forged or replayed user token | JWKS signature, issuer, audience, expiry; `none` and HMAC algorithms refused at start-up | `tests/unit/test_security.py` token cases |
| T5 | A dataset version changed after a baseline was set | Triggers refuse update and delete on cases, judges, results and audit events; order-independent checksums; comparisons refuse a different checksum | `test_stored_cases_and_audit_events_are_immutable`, `test_baseline_delta_and_incompatible_baseline` |
| T6 | Prompt injection steering the judge | Case text inside a fence whose tag is derived from the content, so it cannot be closed from inside; schema-only verdicts with one repair; security metrics are deterministic, never judge-only | `test_case_text_is_fenced_and_cannot_close_the_fence`, `test_verdict_parsing_is_strict` |
| T7 | Secrets stored from traces | Sensitive keys and secret-shaped values redacted in tool arguments, tool outputs and span attributes when traces are mapped; secret-leak evidence keeps only the length | `test_otlp_json_maps_to_one_canonical_trace`, `test_secret_is_detected_but_never_stored_as_evidence` |
| T8 | SSRF through an HTTP integration, a judge URL or the hub source | Registered URLs checked; every connection checked again after DNS; cloud metadata refused even for trusted hosts | `tests/unit/test_security.py` egress cases |
| T9 | Running user code | No endpoint accepts code; Python targets load only from the operator's allowlist | `test_python_targets_need_the_allowlist` |
| T10 | Spend abuse | Per-experiment judge token budget held in the database (reserve before the call, settle after); per-experiment concurrency | `test_budget_refuses_before_calling_the_provider` |
| T11 | Oversized or malformed input | 20 MiB request limit; per-import case limit (50,000), per-case and per-output size limits (256 KiB), 2,000 spans per trace; strict models | `test_validate_reports_bad_lines` and model validation |
| T12 | Gate result forged in CI | In server mode the gate is evaluated by the server from stored results; the CLI only relays the outcome | `test_release_check` |
| T13 | Evaluation libraries phone home | Ragas and DeepEval telemetry opted out before either is imported | `test_framework_wrappers` |
| T14 | Dataset export by the wrong person | Export needs `datasets:export` | Viewer key refused (T2 test) |
| T15 | Script in a report | HTML reports autoescape every value, including case and judge text | `test_html_report_escapes_case_text_and_csv_has_a_row_per_metric` |

## Decisions that carry risk

- **Application answers are stored as returned.** The security evaluators must see the raw answer,
  also when a run is evaluated again after a lost worker. Answers live in the tenant's own rows under
  row security. Purging a dataset version removes case content; results and answers stay.
- **Personal data is not redacted by default.** The redaction module has email and phone patterns
  (`redact(..., personal_data=True)`), but ingestion applies only the secret rules, because
  evaluation datasets often need names and addresses to be meaningful.
- **Regex assertions run in the worker.** A case may carry a `regex` assertion; a pathological
  pattern can slow the worker that evaluates it. Patterns come from the project's own datasets,
  which only members with `datasets:write` can change.

## Out of scope

- Sandboxed execution of user-provided evaluators (not offered).
- Field-level encryption beyond the database's at-rest encryption.
- Proving a judge is correct. Calibration measures agreement with people; it does not make a judge objective.
