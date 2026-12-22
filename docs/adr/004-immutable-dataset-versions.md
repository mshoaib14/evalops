# ADR-004: Immutable, content-addressed dataset versions

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Comparisons are only meaningful if both experiments saw the same cases. Spec §9 requires
immutability; spec §9 also requires retention.

## Options

1. Mutable datasets with an edit history. Easy editing; "which cases did experiment 12 see?"
   needs a history replay.
2. Copy-on-write versions: any change creates a new version; a version's content never changes.

## Decision

Option 2. A version stores the SHA-256 of its canonical case JSON, its case count, parent version,
change summary and author. A new version is made from a parent version plus its changes (cases to add or replace, case keys to remove), in one request. Purge
(retention or a deletion request) removes case payloads but keeps the version row, checksum and
metadata, and marks dependent results `inputs_purged`.

## Consequences

Identical content produces the same checksum, so re-importing an unchanged file is detected.
Storage grows with versions; cases unchanged between versions can be shared by content hash later
if measured size requires it.

## Security and operations

The runtime role has no `UPDATE` on case rows and a trigger refuses it. Purges are audited.

## As built

There is no draft state. A version is created whole, either from a full case list or from a parent
version and its changes, and is immutable from the moment it exists. This removes a mutable table
and a publish step, and every version is still traceable to its parent.
