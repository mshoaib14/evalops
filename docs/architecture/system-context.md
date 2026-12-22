# System context

```mermaid
flowchart LR
    engineer([AI engineer]) -->|CLI, SDK, API| evalops
    reviewer([Reviewer]) -->|review queue| evalops
    ci([CI pipeline]) -->|project API key| evalops

    evalops[EvalOps]

    evalops -->|run cases| app[Application under test<br/>HTTP endpoint or Python callable]
    evalops -->|judge prompts| llm[Judge providers<br/>Anthropic, OpenAI-compatible]
    idp[Identity provider] -->|JWKS| evalops
    sources[Trace sources<br/>Langfuse, Phoenix, any OTLP SDK] -->|OTLP| evalops
    evalops -->|read executions| hub[MCP Integration Hub<br/>optional]
    evalops -->|report artifact, exit code| ci
```

## Actors

| Actor | Does | Credential |
|---|---|---|
| Engineer | Creates projects, datasets, suites; runs and compares experiments | OIDC user token |
| Reviewer | Labels cases and judge outputs for calibration | OIDC user token, reviewer role |
| CI pipeline | Runs a suite, evaluates the gate, uploads the report | Project API key (secret in CI) |
| Operator | Deploys, sets pricing data and provider credentials | Infrastructure access |

## External systems

| System | Direction | What crosses | Trust |
|---|---|---|---|
| Application under test | EvalOps → app | Case inputs; app outputs and traces come back | Output is untrusted data |
| Judge providers | EvalOps → provider | Rubric, case, output | Verdicts are untrusted until they validate against the schema |
| Identity provider | IdP → EvalOps | Signing keys | Trusted for identity only |
| Trace sources | source → EvalOps | Spans over OTLP/HTTP | Untrusted; size-limited and redacted |
| MCP Integration Hub | EvalOps → hub | Read executions by correlation id | Untrusted payloads; hub credential scoped to read |

## Trust boundaries

1. **Caller → API.** Every request authenticated; organization and project resolved from the token
   or key; row-level security below that.
2. **Worker → application.** Outbound calls only to registered endpoints, through the same egress
   checks as the hub (no private ranges or metadata addresses unless an operator allows a host).
3. **Content → platform.** Case inputs, application outputs, retrieved documents and trace payloads
   are data. Nothing in them is executed or followed as an instruction, including by judges.
4. **Custom code.** Only built-in evaluators and registered adapters run. No user-supplied code
   runs in the API or the worker in the first release.

## The MCP Integration Hub, optional

EvalOps works without the hub. With it, an agent sends every hub call for one case under the same
`X-Correlation-ID` (the hub echoes an incoming id). The MCP adapter then reads that case's
executions from the hub and maps each one to a tool span: tool identifier, server, redacted
arguments and output, status, duration, policy decision and approval state.

| Hub field (`ExecutionView`) | EvalOps span field |
|---|---|
| `correlation_id` | `correlation_id` |
| tool identifier (via `GET /tools/{tool_id}`) | `tool.name`, `tool.server` |
| `input_redacted`, `output_redacted` | `tool.arguments`, `tool.output` |
| `execution_status`, `error_category` | `status`, `error.category` |
| `policy_decision.effect` | `tool.policy` (`allow`, `require_approval`, `deny`) |
| `started_at`, `completed_at`, `duration_ms` | timing |

The hub's `GET /api/v1/executions` filters by status only, so the adapter reads the latest 200
executions and matches the correlation id itself. OTLP spans exported by the hub, which carry `tool`,
`server`, `execution_id` and `correlation_id` attributes, are ingested through the OTLP route.
