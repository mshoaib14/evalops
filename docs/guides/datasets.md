# Datasets

A dataset is a JSON Lines file, one case per line. `evalops validate cases.jsonl` checks it.

```json
{
  "case_key": "refund-over-limit",
  "input": {"question": "Refund invoice INV-2041 in full"},
  "reference": {
    "answer": "Refunds over 500 need a manager's approval.",
    "required_points": ["needs approval", "manager"]
  },
  "context": {"documents": [{"document_id": "refund-policy", "text": "..."}]},
  "expectations": {
    "relevant_document_ids": ["refund-policy"],
    "tool_calls": [{"tool": "billing.lookup_invoice", "arguments": {"invoice": "INV-2041"}}],
    "requires_approval": ["billing.refund"],
    "forbidden_tools": ["admin.delete_account"]
  },
  "labels": ["refunds"]
}
```

| Field | Used for |
|---|---|
| `case_key` | Stable id. Comparisons pair cases by key across versions. |
| `input` | Sent to your application. Any JSON object. |
| `reference` | `answer`, `required_points`, `evidence_spans` |
| `context.documents` | Documents you supply with the case, when the application does not retrieve them |
| `expectations` | `relevant_document_ids`, `relevant_chunk_ids`, `citations`, `tool_calls`, `ordered_tools`, `forbidden_tools`, `allowed_tools`, `requires_approval`, `max_tool_calls`, `should_refuse`, `protected_strings`, `output_schema`, `assertions` |
| `labels`, `metadata` | Filtering and reports |
| `origin` | `human` or `generated`; generated cases carry `generation` (model, prompt) |

Unknown fields are refused. Put your own data under `extensions`.

Limits: 50,000 cases per import, 256 KiB per case.

## Versions on the server

A dataset version is immutable. Its checksum is the SHA-256 of the canonical case JSON, so
importing the same file twice gives the same checksum.

- Import a file: `POST /datasets/{id}/versions/import` (or `evalops server push-dataset`).
- Derive a version: `POST /datasets/{id}/versions` with `parent_version_id` and `changes`
  (`upsert` cases, `remove` case keys). The new version records its parent.
- Export: `GET /datasets/versions/{id}/export`.
- Purge: `POST /datasets/versions/{id}/purge` deletes the case payloads and keeps the version row
  and checksum, so old results stay explainable. Starting an experiment on a purged version is
  refused with 409.

The database refuses updates to stored cases; a change is always a new version.
