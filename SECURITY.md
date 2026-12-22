# Security policy

## Reporting a vulnerability

Please report security issues privately through GitHub's
[private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
on this repository. Do not open a public issue.

Include the affected version or commit, the steps to reproduce, and the impact you expect.
I aim to acknowledge a report within five working days.

## Scope

In scope: the API and worker, tenant isolation, API keys and token checks, credential handling,
outbound request protection (SSRF), the judge prompt boundary, and report rendering.

Out of scope: findings that need an already compromised host, a database superuser, or a Python
target that an operator put on the allowlist (allowlisted code runs with the worker's rights).

## Design notes

The threat model and the controls behind each threat are in
[docs/security/threat-model.md](docs/security/threat-model.md).
