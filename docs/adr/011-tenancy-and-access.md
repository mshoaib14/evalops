# ADR-011: Row-level security for tenants; user tokens and project API keys for access

- **Status:** Proposed
- **Date:** 2026-12-22

## Context

Datasets and outputs are sensitive. People sign in through an identity provider; CI cannot.

## Options

1. Application-level filters only. One missed filter leaks data.
2. Forced RLS keyed on the organization per transaction, with roles per project, OIDC tokens for
   people and hashed project API keys for automation.

## Decision

Option 2. Roles: owner, project administrator, engineer, reviewer, viewer, each a set of scopes.
API keys belong to one project, carry a subset of scopes, are shown once and stored hashed.

## Consequences

Project-level access is checked in services; organization isolation is enforced below them.

## Security and operations

Runtime role without `BYPASSRLS`; key creation, use and revocation are audited.
