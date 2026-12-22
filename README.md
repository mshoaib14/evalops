# EvalOps

Release-quality checks for LLM applications, RAG pipelines and AI agents.

EvalOps runs versioned datasets against your application, scores each case with versioned
evaluators (deterministic checks, retrieval metrics, agent trajectory checks, calibrated LLM
judges), compares the result with an accepted baseline, and gives CI a gate decision it can block
a release on. Your application, vector store and agent framework stay where they are.

## Status

The architecture is under review. Design documents:

- [Architecture overview](docs/architecture/overview.md)
- [System context](docs/architecture/system-context.md)
- [Domain model](docs/architecture/domain-model.md)
- [Evaluation engine](docs/architecture/evaluation-engine.md)
- [Experiment lifecycle](docs/architecture/experiment-lifecycle.md)
- [Technology validation](docs/architecture/technology-validation.md)
- [Specification review](docs/architecture/spec-review.md)
- [Threat model](docs/security/threat-model.md)
- [ADRs](docs/adr/README.md)
- [Milestone plan](docs/plan/milestones.md)

## License

[MIT](LICENSE)
